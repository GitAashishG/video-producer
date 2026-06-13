"""Environment health check."""
from __future__ import annotations
import shutil, sys
from pathlib import Path
from .util import run, HOME, WHISPER_MODEL, KOKORO_ONNX, KOKORO_VOICES, has_ffmpeg_filter


def doctor():
    report = {"home": str(HOME), "ok": True, "items": [], "notes": []}

    def add(name, ok, detail=""):
        report["items"].append({"item": name, "ok": bool(ok), "detail": detail})
        if not ok:
            report["ok"] = False

    for tool in ["ffmpeg", "ffprobe", "whisper-cli", "espeak-ng", "tesseract"]:
        p = shutil.which(tool)
        add(tool, p is not None, p or "NOT FOUND")

    # ffmpeg features
    drawtext = has_ffmpeg_filter("drawtext")
    libass = has_ffmpeg_filter("subtitles") or has_ffmpeg_filter("ass")
    ebur = has_ffmpeg_filter("ebur128")
    add("ffmpeg:ebur128", ebur, "loudness available" if ebur else "missing")
    report["notes"].append(
        f"text mode: {'drawtext available' if drawtext else 'PNG overlays (no drawtext)'}; "
        f"captions: {'libass' if libass else 'PNG strips'}")

    # python + deps
    add("python", sys.version_info[:2] >= (3, 11), sys.version.split()[0])
    for mod in ["kokoro_onnx", "soundfile", "PIL", "numpy", "yaml", "jsonschema"]:
        try:
            __import__(mod); add(f"py:{mod}", True, "ok")
        except Exception as e:
            add(f"py:{mod}", False, str(e)[:60])
    try:
        __import__("scenedetect"); add("py:scenedetect", True, "ok (optional)")
    except Exception:
        report["notes"].append("scenedetect not installed (optional)")

    # models
    add("model:whisper", WHISPER_MODEL.exists(), str(WHISPER_MODEL))
    add("model:kokoro", KOKORO_ONNX.exists() and KOKORO_VOICES.exists(),
        str(KOKORO_ONNX.parent))

    # fonts
    from .theme import Theme
    try:
        th = Theme.load("midnight"); th.font("bold", 40)
        add("theme:midnight+fonts", True, "ok")
    except Exception as e:
        add("theme:midnight+fonts", False, str(e)[:80])

    return report
