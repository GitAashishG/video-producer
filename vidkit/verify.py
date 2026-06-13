"""Verification contract: makes Copilot safe to run unattended."""
from __future__ import annotations
import re, subprocess
from .util import run, ffprobe_json, media_duration


def _loudness(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True)
    txt = r.stderr
    I = re.findall(r"I:\s*(-?\d+\.?\d*)\s*LUFS", txt)
    LRA = re.findall(r"LRA:\s*(-?\d+\.?\d*)\s*LU", txt)
    peak = re.findall(r"Peak:\s*(-?\d+\.?\d*)\s*dBFS", txt)
    return {"integrated_lufs": float(I[-1]) if I else None,
            "lra": float(LRA[-1]) if LRA else None,
            "true_peak_dbfs": float(peak[-1]) if peak else None}


def verify(path, expect_dur=None, dur_tol=0.5, lufs_target=(-16.0, -12.0),
           true_peak_max=-1.0, expect_wh=None, expect_fps=None):
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    # decode integrity
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
                       capture_output=True, text=True)
    add("decode_integrity", r.returncode == 0 and not r.stderr.strip(),
        (r.stderr.strip()[:200] or "clean"))

    info = ffprobe_json(path)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    add("has_video", v is not None, v["codec_name"] if v else "missing")
    add("has_audio", a is not None, (f"{a['codec_name']} {a.get('channels')}ch" if a else "missing"))

    dur = float(info["format"].get("duration", 0))
    if expect_dur is not None:
        add("duration_matches_spec", abs(dur - expect_dur) <= dur_tol,
            f"{dur:.2f}s vs {expect_dur:.2f}s (tol {dur_tol})")
    else:
        add("duration_nonzero", dur > 0.5, f"{dur:.2f}s")

    if v and expect_wh:
        add("resolution", (v.get("width"), v.get("height")) == tuple(expect_wh),
            f"{v.get('width')}x{v.get('height')}")
    if v and expect_fps:
        try:
            n, d = v.get("r_frame_rate", "0/1").split("/")
            fps = round(float(n)/float(d), 2)
        except Exception:
            fps = 0
        add("fps", abs(fps - expect_fps) < 0.5, f"{fps}")

    loud = _loudness(path)
    if loud["integrated_lufs"] is not None:
        lo, hi = lufs_target
        add("loudness_in_target", lo <= loud["integrated_lufs"] <= hi,
            f"{loud['integrated_lufs']} LUFS (target {lo}..{hi})")
    if loud["true_peak_dbfs"] is not None:
        add("true_peak_guard", loud["true_peak_dbfs"] <= true_peak_max + 0.1,
            f"{loud['true_peak_dbfs']} dBFS (max {true_peak_max})")

    ok = all(c["pass"] for c in checks)
    return {"ok": ok, "path": str(path), "duration": dur, "loudness": loud, "checks": checks}
