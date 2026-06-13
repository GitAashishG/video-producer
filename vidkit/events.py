"""Assisted event detection: region color-state transitions + OCR search.
Always advisory -- results carry confidence and are meant to seed spec events,
with manual override expected."""
from __future__ import annotations
import tempfile, glob, subprocess
from pathlib import Path
from .util import run, media_duration


def _frames(media, region, start, end, fps, scale=360):
    x, y, w, h = region
    vf = f"crop=in_w*{w}:in_h*{h}:in_w*{x}:in_h*{y},fps={fps},scale={scale}:-1"
    td = tempfile.mkdtemp(prefix="videv_")
    run(["ffmpeg", "-y", "-i", str(media), "-ss", str(start), "-t", str(end-start),
         "-vf", vf, f"{td}/f_%05d.png"])
    return td, sorted(glob.glob(f"{td}/f_*.png"))


def detect_transitions(media, region, start=0.0, end=None, fps=5, debounce=4,
                       min_px=60):
    """region = (x,y,w,h) as fractions; inset & below button rows recommended.
    Classifies each frame as alert(red) / ok(green) / none and returns
    debounced transitions [{at, state, confidence}]."""
    import numpy as np
    from PIL import Image
    if end is None:
        end = media_duration(media)
    td, fr = _frames(media, region, start, end, fps)
    try:
        red, grn = [], []
        for f in fr:
            a = np.asarray(Image.open(f).convert("RGB")).astype(np.int16)
            R, G, B = a[..., 0], a[..., 1], a[..., 2]
            red.append(int(((R > 120) & (R-G > 55) & (R-B > 55)).sum()))
            grn.append(int(((G > 110) & (G-R > 40) & (G-B > 10)).sum()))
        red, grn = np.array(red), np.array(grn)

        def maj(x, w=debounce):
            return np.array([x[max(0, i-w):i+w+1].mean() for i in range(len(x))])
        rs, gs = maj(red), maj(grn)
        state = np.where((rs > gs) & (rs > min_px), 2,
                         np.where((gs > rs) & (gs > min_px), 1, 0))
        names = {0: "none", 1: "ok", 2: "alert"}
        out = []
        for i in range(1, len(state)):
            if state[i] != state[i-1]:
                t = start + i / fps
                denom = (rs[i] + gs[i]) or 1
                conf = round(float(max(rs[i], gs[i]) / denom), 2)
                out.append({"at": round(t, 2), "state": names[int(state[i])], "confidence": conf})
        return out
    finally:
        for f in fr:
            try: Path(f).unlink()
            except OSError: pass
        try: Path(td).rmdir()
        except OSError: pass


def ocr_find(media, text, region=(0.0, 0.0, 1.0, 1.0), start=0.0, end=None, fps=2):
    """Return timestamps where `text` (case-insensitive) appears via tesseract."""
    if end is None:
        end = media_duration(media)
    td, fr = _frames(media, region, start, end, fps, scale=720)
    hits = []
    try:
        for i, f in enumerate(fr):
            r = subprocess.run(["tesseract", f, "stdout", "--psm", "6"],
                               capture_output=True, text=True)
            if text.lower() in (r.stdout or "").lower():
                hits.append(round(start + i / fps, 2))
    finally:
        for f in fr:
            try: Path(f).unlink()
            except OSError: pass
        try: Path(td).rmdir()
        except OSError: pass
    # collapse consecutive hits into ranges
    ranges = []
    for t in hits:
        if ranges and t - ranges[-1][1] <= 1.0/fps + 0.05:
            ranges[-1][1] = t
        else:
            ranges.append([t, t])
    return [{"from": a, "to": b} for a, b in ranges]
