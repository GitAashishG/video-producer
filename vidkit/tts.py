"""Narration TTS: Kokoro (local, default) or Azure Speech (cloud neural/HD)."""
from __future__ import annotations
import json
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr
from .util import KOKORO_ONNX, KOKORO_VOICES, ensure_dir, VidError

_KOKORO = None


def _kokoro():
    global _KOKORO
    if _KOKORO is None:
        from kokoro_onnx import Kokoro
        if not KOKORO_ONNX.exists():
            raise VidError(f"Kokoro model missing: {KOKORO_ONNX} (run: vid install voices)")
        _KOKORO = Kokoro(str(KOKORO_ONNX), str(KOKORO_VOICES))
    return _KOKORO


def _lex_pattern(lexicon):
    """One alternation over every lexicon word (longest first), matched as a whole word."""
    if not lexicon:
        return None
    words = sorted(lexicon, key=len, reverse=True)
    return re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, words)) + r")(?![\w-])")


def lexicon_used(text, lexicon):
    """The lexicon entries that occur in text (they change the audio, so they key the cache)."""
    pat = _lex_pattern(lexicon)
    return {w: lexicon[w] for w in sorted({m.group(1) for m in pat.finditer(text)})} if pat else {}


def _kokoro_text(text, lexicon):
    """Kokoro takes plain text: swap in each alias. IPA-only entries are spoken as written."""
    pat = _lex_pattern(lexicon)
    return pat.sub(lambda m: lexicon[m.group(1)].get("alias") or m.group(1), text) if pat else text


def _kokoro_pcm(text, voice, speed, lexicon=None):
    s, sr = _kokoro().create(_kokoro_text(text, lexicon), voice=voice, speed=speed, lang="en-us")
    return s, sr, 0


def _azure_body(text, lexicon):
    """Escaped SSML text; lexicon words become <phoneme> (ipa) or <sub> (alias)."""
    pat = _lex_pattern(lexicon)
    if not pat:
        return escape(text)
    out, i = [], 0
    for m in pat.finditer(text):
        w, e = m.group(1), lexicon[m.group(1)]
        out.append(escape(text[i:m.start()]))
        out.append(f'<phoneme alphabet="ipa" ph={quoteattr(e["ipa"])}>{escape(w)}</phoneme>' if e.get("ipa")
                   else f'<sub alias={quoteattr(e["alias"])}>{escape(w)}</sub>')
        i = m.end()
    out.append(escape(text[i:]))
    return "".join(out)


def _azure_ssml(text, voice, speed, lexicon=None, style=None, degree=None):
    body = _azure_body(text, lexicon)
    if abs(speed - 1.0) > 1e-6:
        body = f'<prosody rate="{(speed - 1.0) * 100:+.0f}%">{body}</prosody>'
    if style:  # emotion style (MAI and some neural voices), e.g. joyful, excited, hopeful
        deg = f" styledegree={quoteattr(str(degree))}" if degree else ""
        body = f"<mstts:express-as style={quoteattr(style)}{deg}>{body}</mstts:express-as>"
    lang = "-".join(voice.split("-")[:2])
    head = (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
            f"xmlns:mstts='http://www.w3.org/2001/mstts' xml:lang='{lang}'>")
    return f"{head}<voice name={quoteattr(voice)}>{body}</voice></speak>", body


def _azure_pcm(text, voice, speed, region, lexicon=None, style=None, degree=None):
    """Azure Speech REST synthesis. The key comes only from AZURE_SPEECH_KEY in
    the environment; it is never written anywhere. Returns (samples, sr, billed
    chars), where billed chars are everything inside the <voice> element."""
    import io, urllib.request, urllib.error
    import numpy as np, soundfile as sf
    key = os.environ.get("AZURE_SPEECH_KEY")
    if not key:
        raise VidError("tts_provider azure needs AZURE_SPEECH_KEY in the environment, e.g. "
                       "export AZURE_SPEECH_KEY=$(az cognitiveservices account keys list "
                       "-n <speech-resource> -g <rg> --query key1 -o tsv)")
    if not region:
        raise VidError("tts_provider azure needs project.tts_region or AZURE_SPEECH_REGION")
    ssml, billed = _azure_ssml(text, voice, speed, lexicon, style, degree)
    req = urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode("utf-8"), method="POST",
        headers={"Ocp-Apim-Subscription-Key": key,
                 "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "riff-48khz-16bit-mono-pcm",
                 "User-Agent": "vidkit"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            wav = r.read()
    except urllib.error.HTTPError as e:
        raise VidError(f"Azure TTS HTTP {e.code} for voice {voice}: {e.read()[:300]!r}") from None
    s, sr = sf.read(io.BytesIO(wav), dtype="float32")
    return np.asarray(s, dtype=np.float32), sr, len(billed)


TAIL = 0.55  # seconds of silence after each line; a beat snap may shorten a clip into it


def synth(text, out_wav, voice="am_michael", speed=0.96, provider="kokoro", region=None,
          lead=0.30, tail=TAIL, peak=0.89, lexicon=None, style=None, degree=None):
    """Synthesize one line to out_wav. Returns (duration_s, billed_chars). `style` applies
    to Azure voices only (Kokoro has no styles and ignores it)."""
    import numpy as np, soundfile as sf
    if provider == "azure":
        s, sr, billed = _azure_pcm(text, voice, speed, region, lexicon, style, degree)
    elif provider == "kokoro":
        s, sr, billed = _kokoro_pcm(text, voice, speed, lexicon)
    else:
        raise VidError(f"unknown tts_provider: {provider}")
    s = np.asarray(s, dtype=np.float32)
    # trim the engine's own silence (MAI voices add ~0.7 s at the end), keeping 80 ms of
    # room tone, so `lead` and `tail` are the real gaps
    loud = np.flatnonzero(np.abs(s) > 0.0056 * (np.max(np.abs(s)) or 1.0))   # -45 dB re peak
    if len(loud):
        keep = int(0.08 * sr)
        s = s[max(0, loud[0] - keep):loud[-1] + keep]
    s = np.concatenate([np.zeros(int(lead*sr), np.float32), s, np.zeros(int(tail*sr), np.float32)])
    s = (s / (np.max(np.abs(s)) or 1.0)) * peak
    ensure_dir(Path(out_wav).parent)
    sf.write(str(out_wav), s, sr)
    return round(len(s) / sr, 3), billed


def synth_segments(segments, outdir, voice="am_michael", speed=0.96, provider="kokoro",
                   region=None, lexicon=None):
    """segments: list of (id, text) or (id, text, {"style", "degree"}). Returns {id: duration}.
    Incremental: skips re-synth when provider+voice+speed+style+text (and any lexicon
    entries the text uses) are unchanged (cached sidecar).
    Cloud usage accumulates in <outdir>/tts_usage.json (characters billed)."""
    outdir = Path(outdir)
    ensure_dir(outdir)
    dfile = outdir / "durations.json"
    ufile = outdir / "tts_usage.json"
    durs = json.loads(dfile.read_text()) if dfile.exists() else {}
    usage = json.loads(ufile.read_text()) if ufile.exists() else {}
    region = region or os.environ.get("AZURE_SPEECH_REGION")
    for item in segments:
        sid, text = item[0], item[1]
        opts = item[2] if len(item) > 2 else {}
        style = opts.get("style") if provider == "azure" else None
        degree = opts.get("degree") if style else None
        wav = outdir / f"{sid}.wav"
        key = outdir / f"{sid}.key"
        sig = f"{voice}|{speed}|{text}" if provider == "kokoro" else f"{provider}|{voice}|{speed}|{text}"
        if style:
            sig += f"|style={style}:{degree or ''}"
        used = lexicon_used(text, lexicon)
        if used:
            sig += "|lex=" + json.dumps(used, sort_keys=True)
        if wav.exists() and key.exists() and key.read_text() == sig and sid in durs:
            continue
        durs[sid], billed = synth(text, wav, voice=voice, speed=speed, provider=provider,
                                  region=region, lexicon=lexicon, style=style, degree=degree)
        key.write_text(sig)
        if provider != "kokoro":
            u = usage.setdefault(f"{provider}:{voice}", {"chars": 0, "requests": 0})
            u["chars"] += billed
            u["requests"] += 1
            ufile.write_text(json.dumps(usage, indent=2))
    dfile.write_text(json.dumps(durs, indent=2))
    return durs
