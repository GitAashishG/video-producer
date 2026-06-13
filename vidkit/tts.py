"""Kokoro neural TTS."""
from __future__ import annotations
import json
from pathlib import Path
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


def synth(text, out_wav, voice="am_michael", speed=0.96, lead=0.30, tail=0.55, peak=0.89):
    import numpy as np, soundfile as sf
    k = _kokoro()
    s, sr = k.create(text, voice=voice, speed=speed, lang="en-us")
    s = np.asarray(s, dtype=np.float32)
    s = np.concatenate([np.zeros(int(lead*sr), np.float32), s, np.zeros(int(tail*sr), np.float32)])
    s = (s / (np.max(np.abs(s)) or 1.0)) * peak
    ensure_dir(Path(out_wav).parent)
    sf.write(str(out_wav), s, sr)
    return round(len(s) / sr, 3)


def synth_segments(segments, outdir, voice="am_michael", speed=0.96):
    """segments: list of (id, text). Returns {id: duration}. Incremental:
    skips re-synth when text+voice+speed unchanged (cached sidecar)."""
    import json as _json, soundfile as sf
    outdir = Path(outdir)
    ensure_dir(outdir)
    dfile = outdir / "durations.json"
    durs = _json.loads(dfile.read_text()) if dfile.exists() else {}
    for sid, text in segments:
        wav = outdir / f"{sid}.wav"
        key = outdir / f"{sid}.key"
        sig = f"{voice}|{speed}|{text}"
        if wav.exists() and key.exists() and key.read_text() == sig and sid in durs:
            continue
        durs[sid] = synth(text, wav, voice=voice, speed=speed)
        key.write_text(sig)
    dfile.write_text(_json.dumps(durs, indent=2))
    return durs
