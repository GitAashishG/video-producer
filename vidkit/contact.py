"""Accurate, labeled contact sheets (fixes the -ss/PTS timestamp bug)."""
from __future__ import annotations
import tempfile
from pathlib import Path
from .util import run, media_duration, ensure_dir
from .theme import Theme


def contact_sheet(media, out_png, start=0.0, end=None, every=3.0,
                  cols=5, tile_w=384, theme="midnight", crop=None, times=None):
    """Extract one frame every `every` seconds (or at explicit `times`) via ACCURATE seek,
    tile with timestamp labels burned by PIL. crop = (x,y,w,h) as fractions, optional."""
    from PIL import Image, ImageDraw
    th = Theme.load(theme)
    if end is None:
        end = media_duration(media)
    if times is None:
        times = []
        t = start
        while t < end - 1e-6:
            times.append(round(t, 3))
            t += every
    with tempfile.TemporaryDirectory() as td:
        frames = []
        vf = []
        if crop:
            x, y, w, h = crop
            vf.append(f"crop=in_w*{w}:in_h*{h}:in_w*{x}:in_h*{y}")
        vf.append(f"scale={tile_w}:-1")
        vfs = ",".join(vf)
        for i, tt in enumerate(times):
            fp = Path(td) / f"f{i:04d}.png"
            # hybrid seek: fast input-seek to (tt-1) then accurate 1s decode.
            # Fast (decodes ~1s, not O(tt)) AND frame-accurate for long videos.
            pre = max(0.0, tt - 1.0)
            post = tt - pre
            run(["ffmpeg", "-y", "-ss", f"{pre}", "-i", str(media), "-ss", f"{post}",
                 "-frames:v", "1", "-vf", vfs, str(fp)])
            frames.append((tt, Image.open(fp).convert("RGB")))
        if not frames:
            raise ValueError("no frames extracted")
        fw, fh = frames[0][1].size
        rows = (len(frames) + cols - 1) // cols
        label_h = 34
        cell_h = fh + label_h
        sheet = Image.new("RGB", (cols * fw, rows * cell_h), (12, 13, 18))
        d = ImageDraw.Draw(sheet)
        font = th.font("demi", 24)
        for i, (tt, im) in enumerate(frames):
            r, c = divmod(i, cols)
            x0, y0 = c * fw, r * cell_h
            d.rectangle([x0, y0, x0 + fw, y0 + label_h], fill=(20, 22, 32))
            d.text((x0 + 8, y0 + 4), f"{tt:.1f}s", font=font, fill=(245, 191, 66))
            sheet.paste(im, (x0, y0 + label_h))
        ensure_dir(Path(out_png).parent)
        sheet.save(out_png)
    return {"out": str(out_png), "frames": len(frames), "start": start, "end": end, "every": every}


def phone_sheet(media, out_png, at=None, n=6, width=390, cols=3, theme="midnight"):
    """Frames scaled to a phone held upright (390 px wide): the check that captions and
    overlays still read where most people watch. Default: n frames from start to end."""
    dur = media_duration(media)
    if not at:
        at = [round(0.5 + i * (dur - 1.0) / max(1, n - 1), 2) for i in range(n)]
    rep = contact_sheet(media, out_png, times=at, cols=cols, tile_w=width, theme=theme)
    return {**rep, "times": at, "width": width}
