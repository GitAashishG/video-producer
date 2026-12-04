"""Deterministic renderer: project spec -> clips -> concat -> mux."""
from __future__ import annotations
import hashlib, json, subprocess, sys
from pathlib import Path
from .util import parse_time, ensure_dir, media_duration, run, VidError
from .spec import IMAGE_EXT
from .theme import Theme
from .gfx import Gfx
from . import tts as ttsmod
from . import audio as audiomod
from .captions import split_lines, timed

# quality -> (x264 preset, CRF, max kbit/s at 1920x1080 or None). The final cap keeps
# busy footage (sim renders hit 8.3 Mbit/s at CRF 18 alone) at a deliverable size.
PRESETS = {"draft": ("veryfast", "26", None), "final": ("medium", "18", 6000)}
# Clips are cached; a change to the code that draws or encodes them must invalidate them.
_CODE_SIG = hashlib.sha256(b"".join((Path(__file__).parent / f).read_bytes()
                                    for f in ("render.py", "gfx.py", "theme.py", "captions.py"))).hexdigest()[:12]
LEAD, TAIL = 0.30, 0.55     # silence tts.synth puts around each narration line


class Renderer:
    def __init__(self, spec, log=print):
        self.spec = spec
        self.log = log
        self.proj = spec["project"]
        self.out = self.proj["output"]
        self.W, self.H, self.FPS = self.out["width"], self.out["height"], self.out["fps"]
        self.theme = Theme.load(self.proj["theme"])
        acc = self.proj.get("accent")
        if acc:  # per-project (preset) accent: a palette key or [r, g, b]
            pal = self.theme.palette
            if isinstance(acc, str) and acc not in pal:
                raise VidError(f"accent {acc!r} isn't a palette colour ({', '.join(pal)})")
            pal["accent"] = list(pal[acc] if isinstance(acc, str) else acc)
        self.gfx = Gfx(self.theme, self.W, self.H)
        self.sources = Path(self.proj["sources_dir"])
        sp = Path(spec.get("_spec_path", self.sources / "project.yaml")).resolve()
        self.bdir = ensure_dir(sp.parent / ".vidbuild")
        self.adir = ensure_dir(self.bdir / "narration")
        self.gdir = ensure_dir(self.bdir / "gfx")
        self.cdir = ensure_dir(self.bdir / "clips")
        self.outdir = ensure_dir(sp.parent / "out")
        self.events = dict(spec.get("events", {}))
        ev = self.bdir / "events.json"
        if ev.exists():
            self.events.update({k: v.get("at", v) if isinstance(v, dict) else v
                                for k, v in json.loads(ev.read_text()).items()})
        self.durs = {}
        self.transcripts = {}
        self._shared_cache = set()

    # ---------- pipeline ----------
    def run(self):
        self._tts()
        self._resolve_durations()
        self._snap()
        self._source_audio()
        clips = [self._build_clip(seg) for seg in self.spec["segments"]]
        master = self._concat(clips)
        total = sum(self.durs[s["id"]] for s in self.spec["segments"])
        mix = self._audio(total)
        final = self._mux(master, mix)
        vtt = self._write_vtt(final)
        self.log(f"DONE -> {final} (+ {vtt.name})")
        return final

    def _write_vtt(self, final):
        """WebVTT sidecar with the same line breaks and timing as the burned captions,
        covering every narrated or source-audio segment (title cards included)."""
        def ts(t):
            ms = int(round(t * 1000))
            return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"
        cues, t0 = ["WEBVTT", ""], 0.0
        for seg in self.spec["segments"]:
            dur = self.durs[seg["id"]]
            for txt, a, b in self._cues(seg, dur):
                cues += [f"{ts(t0 + a)} --> {ts(t0 + b)}", txt, ""]
            t0 += dur
        out = final.with_suffix(".vtt")
        out.write_text("\n".join(cues))
        return out

    # ---------- steps ----------
    def _tts(self):
        def opts(s):
            st = s.get("style", self.proj.get("voice_style"))
            return {"style": None if st in (None, "none") else st, "degree": s.get("styledegree")}
        items = [(s["id"], s["narration"], opts(s)) for s in self.spec["segments"] if s.get("narration")]
        if items:
            self.log(f"TTS: {len(items)} narration segments "
                     f"({self.proj['tts_provider']}, voice={self.proj['voice']}"
                     f"{', style=' + self.proj['voice_style'] if self.proj.get('voice_style') else ''})")
            self.durs.update(ttsmod.synth_segments(items, self.adir,
                             voice=self.proj["voice"], speed=self.proj["tts_speed"],
                             provider=self.proj["tts_provider"],
                             region=self.proj.get("tts_region"),
                             lexicon=self.proj.get("lexicon")))

    def _resolve_durations(self):
        for s in self.spec["segments"]:
            if s["id"] in self.durs:
                if s.get("duration"):  # explicit override extends/sets
                    self.durs[s["id"]] = max(self.durs[s["id"]], float(s["duration"]))
            elif s.get("duration"):
                self.durs[s["id"]] = float(s["duration"])
            else:
                self.durs[s["id"]] = 5.0

    # ---------- music bed and beat grid ----------
    def _music_cfg(self):
        m = self.proj.get("music")
        return m if isinstance(m, dict) else None

    def _music_wav(self):
        """The bed decoded once to 48 kHz stereo, cached by source size and mtime."""
        m = self._music_cfg()
        src = self.sources / m["file"]
        st = src.stat()
        out, key = self.bdir / "music-48k.wav", self.bdir / "music-48k.key"
        sig = f"{src}|{st.st_size}:{int(st.st_mtime)}"
        if not (out.exists() and key.exists() and key.read_text() == sig):
            run(["ffmpeg", "-y", "-i", str(src), "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_f32le", str(out)])
            key.write_text(sig)
        return out

    def _beat_grid(self):
        from .beats import beat_grid
        m = self._music_cfg()
        return beat_grid(self._music_wav(), bpm=m.get("bpm"), offset=m.get("offset"), cache_dir=self.bdir)

    def _snap(self):
        """Move each segment boundary onto the music's beat grid, within `tolerance` later
        or, for narrated segments, up to 0.4 s earlier into the trailing silence, so no word
        is cut; falls back to half-beats. `snap: bar` holds to the next downbeat instead.
        Logs what it couldn't snap."""
        m = self._music_cfg()
        if not m or m.get("snap", "beat") == "off":
            return
        g = self._beat_grid()
        start, tol = float(m.get("start", 0)), float(m.get("tolerance", 0.25))
        beats = [b - start for b in g["beats"] if b >= start]
        bars = [b - start for b in g["downbeats"] if b >= start]
        halves = sorted(beats + [b + g["period"] / 2 for b in beats])

        def nearest(pts, x, lo, hi):
            c = [p for p in pts if lo <= p <= hi]
            return min(c, key=lambda p: abs(p - x)) if c else None

        t, report = 0.0, []
        for seg in self.spec["segments"][:-1]:
            sid = seg["id"]; end = t + self.durs[sid]
            mode = seg.get("snap", "off" if seg.get("audio") == "source" else m.get("snap", "beat"))
            if mode == "off":
                report.append({"id": sid, "mode": "off", "end": round(end, 3)}); t = end; continue
            back = ttsmod.TAIL - 0.15 if seg.get("narration") else tol
            if mode == "bar":  # hold to the next downbeat (at most one bar later)
                p = nearest(bars, end - back, end - back, end + 4 * g["period"])
            else:
                p = nearest(beats, end, end - back, end + tol)
                if p is None:
                    p = nearest(halves, end, end - back, end + tol); mode = "half" if p is not None else mode
            if p is None or p <= t + 0.2:
                report.append({"id": sid, "mode": "unsnapped", "end": round(end, 3)}); t = end; continue
            self.durs[sid] = p - t
            report.append({"id": sid, "mode": mode, "end": round(p, 3), "moved": round(p - end, 3)})
            t = p
        (self.bdir / "snap.json").write_text(json.dumps({"bpm": g["bpm"], "offset": g["offset"], "start": start,
                                                         "boundaries": report}, indent=2))
        moved = [r for r in report if "moved" in r]
        miss = [r["id"] for r in report if r["mode"] == "unsnapped"]
        self.log(f"BEAT: {g['bpm']} BPM; snapped {len(moved)} of {len(report)} boundaries"
                 f"{', unsnapped: ' + ', '.join(miss) if miss else ''}")

    def _source_audio(self):
        """Segments with `audio: source` keep the footage's own sound (a presenter's voice)
        instead of TTS: extract it as that segment's narration track, and transcribe it once
        for captions. The transcript (.vidbuild/transcripts/<id>.json) is regenerated only
        when the source, start or duration change, so hand corrections to its text stick."""
        from .transcribe import transcribe
        tdir = self.bdir / "transcripts"
        for seg in self.spec["segments"]:
            if seg.get("audio") != "source":
                continue
            sid, dur = seg["id"], self.durs[seg["id"]]
            src = self.sources / seg["source"]
            ss = parse_time(seg["start"], self.events)
            st = src.stat()
            sig = f"source|{src}|{st.st_size}:{int(st.st_mtime)}|{ss}|{dur:.3f}"
            wav, key = self.adir / f"{sid}.wav", self.adir / f"{sid}.key"
            if not (wav.exists() and key.exists() and key.read_text() == sig):
                if ss + dur > media_duration(src) + 0.05:
                    raise VidError(f"{sid}: needs {dur:.2f}s of {src.name} from {ss}s; it's shorter")
                self.log(f"  source audio {sid}  {dur:.2f}s from {src.name} @ {ss}s")
                run(["ffmpeg", "-y", "-ss", str(ss), "-t", f"{dur:.3f}", "-i", str(src), "-vn",
                     "-af", "loudnorm=I=-16:TP=-2:LRA=11", "-ac", "1", "-ar", "48000", str(wav)])
                key.write_text(sig)
            tj, tk = tdir / f"{sid}.json", tdir / f"{sid}.key"
            if not (tj.exists() and tk.exists() and tk.read_text() == sig):
                ensure_dir(tdir)
                transcribe(wav, out_json=tj)
                tk.write_text(sig)
            self.transcripts[sid] = json.loads(tj.read_text())["segments"]

    def _save(self, img, name):
        p = self.gdir / name
        img.save(p)
        return p

    def _shared(self, name, factory):
        p = self.gdir / f"_{name}.png"
        if name not in self._shared_cache or not p.exists():
            factory().save(p)
            self._shared_cache.add(name)
        return p

    # ---------- overlays ----------
    def _anchor(self, pos, w, h, state, m=60):
        W, H = self.W, self.H
        if pos == "full":
            return (0, 0)
        table = {
            "top-right": (W-w-m, 110), "tr": (W-w-m, 110),
            "top-left": (m, 96), "tl": (m, 96),
            "top-center": ((W-w)//2, 92), "tc": ((W-w)//2, 92),
            "bottom-left": (80, H-h-70), "bl": (80, H-h-70),
            "bottom-right": (W-w-m, H-h-70), "br": (W-w-m, H-h-70),
            "center-right": (W-w-m, (H-h)//2), "cr": (W-w-m, (H-h)//2),
            "center-left": (m, (H-h)//2), "cl": (m, (H-h)//2),
            "center": ((W-w)//2, (H-h)//2),
            "abovecam": (W-w-70, 628),
        }
        if pos in ("below-prev", "below"):  # stack under the previous badge, same side
            px, py, pw, ph = state.get("last_badge", ((W-w)//2, 92, w, 0))
            if px + pw/2 < W/3:
                x = px
            elif px + pw/2 > 2*W/3:
                x = px + pw - w
            else:
                x = (W-w)//2
            return (x, py + ph - 18)
        return table.get(pos, ((W-w)//2, 92))

    def _seg_overlays(self, seg, dur):
        """Return list of (png_path, x, y, t0, t1, fade)."""
        ov = []
        state = {}
        cap = self.theme.dip

        def add(img, name, pos, t0, t1, fd=0.3, is_badge=False):
            w, h = img.size
            p = self._save(img, f"{seg['id']}_{name}.png")
            x, y = self._anchor(pos, w, h, state)
            if is_badge:
                state["last_badge"] = (x, y, w, h)
            ov.append((p, x, y, max(0.0, t0), min(dur, t1), fd))

        def add_full(shared, factory, t0, t1, fd=0.3):
            p = self._shared(shared, factory)
            ov.append((p, 0, 0, max(0.0, t0), min(dur, t1), fd))

        fx = seg.get("fx", {})
        card = seg.get("card") or {}
        if seg["kind"] == "title" and card.get("style") == "plate" and card.get("title"):
            p = self._save(self.gfx.plate_text(card), f"{seg['id']}_plate.png")
            ov.append((p, 0, 0, float(card.get("text_in", 0.0)), dur, 0.04))
        if fx.get("generated"):  # honest label on AI imagery
            label = fx["generated"] if isinstance(fx["generated"], str) else "Generated"
            add(self.gfx.tag(label), "gen", "top-right", 0, dur, 0.2)
        if fx.get("vignette"):
            add_full("vignette", self.gfx.vignette, 0, dur, 0.01)
        if fx.get("scrim", seg.get("lower_third") is not None):
            add_full("scrim", self.gfx.scrim_bottom, 0, dur, 0.01)
        af = fx.get("alert_frame")
        if af:
            color = af.get("color", "danger") if isinstance(af, dict) else "danger"
            at = parse_time(af.get("at", 0), self.events) if isinstance(af, dict) else 0
            until = parse_time(af.get("until", dur), self.events) if isinstance(af, dict) else dur
            add_full(f"alert_{color}", lambda: self.gfx.alert_frame(color), at, until)

        lt = seg.get("lower_third")
        if lt:
            img = self.gfx.lower_third(lt.get("kicker", ""), lt.get("title", ""), lt.get("accent", "accent"))
            add(img, "lt", "bottom-left",
                parse_time(lt.get("at", 0.8), self.events),
                parse_time(lt.get("until", min(dur, 8.0)), self.events))

        ct = seg.get("camera_tag")
        if ct:
            b = self.theme.badge(ct.get("badge", "info"))
            img = self.gfx.badge(b["icon"], ct.get("text", "LIVE CAMERA"), b["color"])
            add(img, "camtag", ct.get("anchor", "abovecam"),
                parse_time(ct.get("at", 0), self.events),
                parse_time(ct.get("until", dur), self.events))

        for i, co in enumerate(seg.get("callouts", [])):
            b = self.theme.badge(co.get("badge", "info"))
            img = self.gfx.badge(b["icon"], co.get("text", ""), b["color"],
                                 sub=co.get("sub"), big=b.get("big", False))
            add(img, f"co{i}", co.get("anchor", "top-right"),
                parse_time(co.get("at", 0), self.events),
                parse_time(co.get("until", dur), self.events), is_badge=True)

        cc = seg.get("config_card")
        if cc:
            img = self.gfx.config_card(cc.get("title", ""), cc.get("kicker", "CONFIG"),
                                       cc.get("rows", []), width=int(cc.get("width", 760)))
            add(img, "cfg", cc.get("anchor", "center-right"),
                parse_time(cc.get("at", 1.0), self.events),
                parse_time(cc.get("until", dur), self.events))

        if self.proj.get("captions") and seg["kind"] == "footage" and not seg.get("lower_third"):
            margin = int(seg.get("caption_margin", self.proj.get("caption_margin", 64)))
            for j, (txt, t0, t1) in enumerate(self._cues(seg, dur)):
                img = self.gfx.caption(txt)
                w, h = img.size
                p = self._save(img, f"{seg['id']}_cap{j}.png")
                ov.append((p, (self.W - w)//2, self.H - h - margin, t0, t1, 0.18))
        return ov

    def _cues(self, seg, dur):
        """Caption cues [(text, start, end)] within a segment: narration spread over the
        TTS line, or source audio's transcript, line-broken at phrase boundaries."""
        maxc = self.theme.captions.get("max_chars", 42)
        if seg.get("narration"):
            return timed(split_lines(seg["narration"], maxc), LEAD, dur - TAIL)
        out = []
        for s in self.transcripts.get(seg["id"], []):
            a, b = max(0.0, s["start"]), min(dur, s["end"])
            if s["text"].strip() and b > a:
                out += timed(split_lines(s["text"], maxc), a, b)
        return out

    # ---------- clip building ----------
    def _encoder(self):
        """x264 args for this quality; the bitrate cap scales with the frame area."""
        preset, crf, kbps = PRESETS.get(self.out["quality"], PRESETS["final"])
        args = ["-preset", preset, "-crf", crf]
        if kbps:
            cap = int(kbps * self.W * self.H / (1920 * 1080))
            args += ["-maxrate", f"{cap}k", "-bufsize", f"{2 * cap}k"]
        return args

    def _clip_key(self, seg, dur):
        parts = [json.dumps(seg, sort_keys=True), f"{dur:.3f}",
                 f"{self.W}x{self.H}@{self.FPS}", " ".join(self._encoder()),
                 json.dumps(self.theme.data, sort_keys=True), _CODE_SIG,
                 f"cap={self.proj.get('captions')}:{self.proj.get('caption_margin', 64)}",
                 json.dumps(self.transcripts.get(seg["id"]))]  # hand-corrected captions re-render
        if seg["kind"] == "footage" or (seg.get("card") or {}).get("image"):
            src = self.sources / (seg["source"] if seg["kind"] == "footage" else seg["card"]["image"])
            if src.exists():
                st = src.stat(); parts.append(f"{st.st_size}:{int(st.st_mtime)}")
        return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]

    def _build_clip(self, seg):
        sid = seg["id"]; dur = self.durs[sid]
        out = self.cdir / f"{sid}.mp4"
        keyf = self.cdir / f"{sid}.key"
        key = self._clip_key(seg, dur)
        if out.exists() and keyf.exists() and keyf.read_text() == key:
            self.log(f"  clip {sid}  {dur:.2f}s  [cached]")
            return out
        inputs, fc = [], []

        W2, H2, df = int(self.W * 1.5), int(self.H * 1.5), max(1, int(round(dur * self.FPS)))
        kb = lambda amt: (f"zoompan=z='1+{amt}*on/{df}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                          f"d=1:s={self.W}x{self.H}:fps={self.FPS}")
        if seg["kind"] == "title" and seg["card"].get("style") == "plate":
            card = seg["card"]   # a full-bleed still with a slow push-in; words come as an overlay
            inputs += ["-loop", "1", "-framerate", str(self.FPS), "-t", f"{dur}", "-i", str(self.sources / card["image"])]
            dim = float(card.get("dim", 0.0))
            fc.append(f"[0:v]scale={W2}:{H2}:force_original_aspect_ratio=increase,crop={W2}:{H2},"
                      f"eq=brightness={-dim:.3f},{kb(float(card.get('zoom', 0.06)))},setsar=1[base]")
            fin = seg.get("fin", 0.0); fout = seg.get("fout", 0.0)
        elif seg["kind"] == "title":
            card = seg["card"]
            img = self.gfx.card(card.get("style", "part"), card)
            cp = self._save(img, f"{sid}_card.png")
            inputs += ["-loop", "1", "-framerate", str(self.FPS), "-t", f"{dur}", "-i", str(cp)]
            fc.append(f"[0:v]scale={W2}:{H2},"
                      f"zoompan=z='min(zoom+0.0006,1.085)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                      f"d={df}:s={self.W}x{self.H}:fps={self.FPS},setsar=1[base]")
            fin = seg.get("fin", self.theme.dip); fout = seg.get("fout", self.theme.dip)
        else:
            src = self.sources / seg["source"]
            speed = float(seg.get("speed", 1.0))
            if src.suffix.lower() in IMAGE_EXT:  # still: hold for the narration
                inputs += ["-loop", "1", "-framerate", str(self.FPS), "-t", f"{dur}", "-i", str(src)]
                pre = ""
            else:  # speed > 1 plays dur*speed seconds of source in dur seconds
                ss = parse_time(seg["start"], self.events)
                need, avail = dur * speed, media_duration(src) - ss
                if need > avail + 0.05:
                    raise VidError(f"{sid}: needs {need:.2f}s of {src.name} from {ss}s, only "
                                   f"{avail:.2f}s left (lower speed or start, or trim narration)")
                inputs += ["-ss", str(ss), "-t", f"{need:.3f}", "-i", str(src)]
                pre = f"setpts=PTS/{speed}," if speed != 1.0 else ""
            if seg.get("crop"):  # [x, y, w, h] fractions: frame a region of the source
                cx, cy, cw, ch = (float(v) for v in seg["crop"])
                pre += f"crop=iw*{cw}:ih*{ch}:iw*{cx}:ih*{cy},"
            fc.append(f"[0:v]{pre}scale={self.W}:{self.H}:force_original_aspect_ratio=increase,"
                      f"crop={self.W}:{self.H},gblur=sigma=26,eq=brightness=-0.13:saturation=0.9,setsar=1[bg]")
            fc.append(f"[0:v]{pre}scale={self.W}:{self.H}:force_original_aspect_ratio=decrease,setsar=1[fg]")
            fkb = (seg.get("fx") or {}).get("kenburns")
            if fkb and src.suffix.lower() in IMAGE_EXT:  # slow push-in on a still
                amt = float(fkb.get("zoom", 0.06)) if isinstance(fkb, dict) else 0.06
                fc.append(f"[bg][fg]overlay=(W-w)/2:(H-h)/2,scale={W2}:{H2},{kb(amt)},setsar=1[base]")
            else:
                fc.append("[bg][fg]overlay=(W-w)/2:(H-h)/2[base]")
            fin = seg.get("fin", 0.0); fout = seg.get("fout", 0.0)

        last = "base"; idx = 1
        for (png, x, y, t0, t1, fd) in self._seg_overlays(seg, dur):
            inputs += ["-loop", "1", "-framerate", str(self.FPS), "-t", f"{dur}", "-i", str(png)]
            # fade out so the overlay is gone at t1: back-to-back captions never overlap
            fc.append(f"[{idx}:v]format=rgba,fade=in:st={t0:.2f}:d={fd}:alpha=1,"
                      f"fade=out:st={max(t0 + fd, t1 - fd):.2f}:d={fd}:alpha=1[o{idx}]")
            fc.append(f"[{last}][o{idx}]overlay={int(x)}:{int(y)}[b{idx}]")
            last = f"b{idx}"; idx += 1

        tail = []
        if fin > 0:
            tail.append(f"fade=t=in:st=0:d={fin}")
        if fout > 0:
            tail.append(f"fade=t=out:st={dur-fout:.2f}:d={fout}")
        tail.append("format=yuv420p")
        fc.append(f"[{last}]" + ",".join(tail) + "[outv]")

        cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(fc),
               "-map", "[outv]", "-r", str(self.FPS), "-c:v", "libx264", *self._encoder(),
               "-pix_fmt", "yuv420p", "-t", f"{dur}", str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise VidError(f"render failed for {sid}:\n{r.stderr[-2500:]}")
        keyf.write_text(key)
        self.log(f"  clip {sid}  {dur:.2f}s")
        return out

    def _concat(self, clips):
        lst = self.bdir / "concat.txt"
        lst.write_text("".join(f"file '{c}'\n" for c in clips))
        master = self.bdir / "master_video.mp4"
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c", "copy", str(master)], capture_output=True, text=True, check=True)
        return master

    def _audio(self, total):
        order = [s["id"] for s in self.spec["segments"]]
        mix = self.bdir / "mix.wav"
        mc = self._music_cfg()
        if mc:  # a music track: ducked, dropped where asked, ending on the last segment
            grid = self._beat_grid()
            end_at = total - self.durs[order[-1]]
            mutes, t = [], 0.0
            for s in self.spec["segments"]:
                if s.get("music_off"):
                    mutes.append((t, t + self.durs[s["id"]]))
                t += self.durs[s["id"]]
            audiomod.build_mix_file(self.adir, order, mix, self._music_wav(), start=float(mc.get("start", 0)),
                                    level=float(mc.get("level", 0.4)), duck_db=float(mc.get("duck_db", 8)),
                                    total_dur=total, durations=self.durs, end_at=end_at,
                                    end=mc.get("end", "hit"), beat=grid["period"], mutes=mutes)
            return mix
        m = self.theme.music
        audiomod.build_mix(self.adir, order, mix, music=self.proj["music"],
                           base_level=m["base_level"], duck_db=m["duck_db"], total_dur=total,
                           durations=self.durs)
        return mix

    def _loudnorm_measure(self, mix):
        import json as _json, re as _re
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(mix),
                            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                            "-f", "null", "-"], capture_output=True, text=True)
        m = _re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, _re.S)
        return _json.loads(m.group(0)) if m else {}

    def _mux(self, master, mix):
        final = self.outdir / f"{self.proj['name']}.mp4"
        m = self._loudnorm_measure(mix)
        # loudnorm works at 192 kHz; limit at 48 kHz with 2 dB headroom, because AAC
        # encoding can overshoot a -1.4 dBFS sample peak past 0 dBTP (seen: +0.6 dBTP)
        lim = "aresample=48000,alimiter=limit=0.79:level=false"
        if m:
            af = ("loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:"
                  f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                  f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:"
                  f"offset={m['target_offset']},{lim}")
        else:
            af = f"loudnorm=I=-14:TP=-1.5:LRA=11,{lim}"
        subprocess.run(["ffmpeg", "-y", "-i", str(master), "-i", str(mix),
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                        "-af", af, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                        "-movflags", "+faststart", "-shortest", str(final)],
                       capture_output=True, text=True, check=True)
        return final


def render(spec, log=print):
    return Renderer(spec, log=log).run()
