"""Shared utilities for vidkit."""
from __future__ import annotations
import os, json, subprocess, shlex, hashlib
from pathlib import Path

HOME = Path(os.environ.get("VIDEO_PRODUCER_HOME", str(Path.home() / "video-producer")))
MODELS = HOME / "models"
THEMES = HOME / "themes"
PRESET_DIR = HOME / "presets"
WHISPER_MODEL = MODELS / "ggml-small.en.bin"
WHISPER_LARGE = MODELS / "ggml-large-v3-turbo.bin"
KOKORO_ONNX = MODELS / "kokoro" / "kokoro-v1.0.onnx"
KOKORO_VOICES = MODELS / "kokoro" / "voices-v1.0.bin"


class VidError(RuntimeError):
    pass


def run(cmd, check=True, capture=True):
    """Run a command (list or str). Returns CompletedProcess."""
    if isinstance(cmd, str):
        cmd = shlex.split(cmd)
    r = subprocess.run(cmd, capture_output=capture, text=True)
    if check and r.returncode != 0:
        tail = (r.stderr or "")[-3000:]
        raise VidError(f"command failed ({r.returncode}): {' '.join(cmd[:6])}...\n{tail}")
    return r


def ffprobe_json(path):
    r = run(["ffprobe", "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)])
    return json.loads(r.stdout)


def media_duration(path):
    info = ffprobe_json(path)
    return float(info["format"]["duration"])


def has_ffmpeg_filter(name):
    r = run(["ffmpeg", "-hide_banner", "-filters"], check=False)
    return any(line.split()[1:2] == [name] or f" {name} " in line
               for line in r.stdout.splitlines())


def file_hash(path, length=12):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:length]


def parse_time(v, events=None):
    """Accept float seconds, 'mm:ss.s', 'hh:mm:ss', or 'event:name'."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s.startswith("event:"):
        key = s.split(":", 1)[1]
        if not events or key not in events:
            raise VidError(f"unresolved event reference: {s}")
        return float(events[key])
    if ":" in s:
        parts = [float(p) for p in s.split(":")]
        sec = 0.0
        for p in parts:
            sec = sec * 60 + p
        return sec
    return float(s)


def ensure_dir(p):
    Path(p).mkdir(parents=True, exist_ok=True)
    return Path(p)


def rgba(color, alpha=255):
    """color: [r,g,b] or [r,g,b,a] list/tuple -> (r,g,b,a)."""
    c = list(color)
    if len(c) == 3:
        c = c + [alpha]
    return tuple(int(x) for x in c)
