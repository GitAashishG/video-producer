"""Whisper.cpp transcription of source footage (for understanding)."""
from __future__ import annotations
import json, tempfile, os
from pathlib import Path
from .util import run, WHISPER_MODEL, WHISPER_LARGE, ensure_dir, VidError


def _extract_audio(media, wav, normalize=True):
    af = "loudnorm=I=-16:TP=-1.5:LRA=11" if normalize else "anull"
    run(["ffmpeg", "-y", "-i", str(media), "-vn", "-af", af, "-ac", "1", "-ar", "16000", str(wav)])


def transcribe(media, model=None, out_json=None, normalize=True):
    """Return {'text': str, 'segments': [{start,end,text}]} using whisper-cli.
    Quality bias: defaults to large-v3-turbo when present, else small.en."""
    if model:
        model = Path(model)
    else:
        model = WHISPER_LARGE if WHISPER_LARGE.exists() else WHISPER_MODEL
    if not model.exists():
        raise VidError(f"whisper model missing: {model} (run: vid install whisper)")
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "a.wav"
        _extract_audio(media, wav, normalize)
        base = Path(td) / "out"
        run(["whisper-cli", "-m", str(model), "-f", str(wav), "-oj", "-of", str(base), "--no-prints"])
        data = json.loads((base.with_suffix(".json")).read_text())
    segs = []
    for s in data.get("transcription", []):
        off = s.get("offsets", {})
        segs.append({
            "start": off.get("from", 0) / 1000.0,
            "end": off.get("to", 0) / 1000.0,
            "text": s.get("text", "").strip(),
        })
    result = {"text": " ".join(s["text"] for s in segs), "segments": segs}
    if out_json:
        ensure_dir(Path(out_json).parent)
        Path(out_json).write_text(json.dumps(result, indent=2))
    return result
