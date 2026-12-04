"""Beat grid for a music bed: onset envelope, tempo by autocorrelation (or a given BPM),
and the phase that best fits the onsets. Library tracks hold a steady tempo, so a fixed
grid (offset + k * period) is enough and needs nothing beyond numpy."""
from __future__ import annotations
import hashlib, json
from pathlib import Path

SR, NFFT, HOP = 22050, 2048, 256
FPS = SR / HOP


def _load(path):
    import numpy as np, soundfile as sf
    a, sr = sf.read(str(path), dtype="float32")
    if a.ndim > 1:
        a = a.mean(axis=1)
    if sr != SR:
        a = np.interp(np.linspace(0, len(a), int(len(a) * SR / sr), endpoint=False), np.arange(len(a)), a)
    return a.astype(np.float32)


def onset_envelope(a):
    """Log spectral flux on log-spaced bands, detrended and normalised (frames at FPS)."""
    import numpy as np
    from numpy.lib.stride_tricks import sliding_window_view as swv
    win = np.hanning(NFFT).astype(np.float32)
    frames = swv(np.pad(a, NFFT // 2), NFFT)[::HOP] * win
    P = np.abs(np.fft.rfft(frames, axis=1)).T ** 2
    freqs = np.fft.rfftfreq(NFFT, 1 / SR)
    edges = np.geomspace(30, 11000, 41)
    bands = np.stack([P[(freqs >= lo) & (freqs < hi)].sum(0) for lo, hi in zip(edges, edges[1:])])
    L = np.log1p(1000 * bands / (bands.max() + 1e-12))
    flux = np.maximum(0, np.diff(L, axis=1, prepend=L[:, :1])).mean(0)
    k = max(1, int(0.37 * FPS))
    env = np.maximum(flux - np.convolve(flux, np.ones(k) / k, mode="same"), 0)
    return env / (env.std() + 1e-9)


def estimate_bpm(env, lo=70, hi=170):
    """Tempo at the beat level, weighted toward 120 BPM to avoid octave errors."""
    import numpy as np
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    lags = np.arange(1, len(ac))
    bpm = 60 * FPS / lags
    ok = (bpm >= lo) & (bpm <= hi)
    w = np.exp(-0.5 * np.log2(bpm / 120) ** 2)
    lag = int(lags[np.argmax(np.where(ok, ac[1:] * w, 0))])
    y0, y1, y2 = ac[lag - 1], ac[lag], ac[lag + 1]
    den = y0 - 2 * y1 + y2
    frac = 0.5 * (y0 - y2) / den if den else 0.0
    return 60 * FPS / (lag + frac)


def _grid_energy(env, period_s, steps=48):
    """(energy, offset_s) of the best-phased grid at this period, on the interpolated
    envelope so a long track's grid doesn't drift from rounding."""
    import numpy as np
    p = period_s * FPS
    x = np.arange(len(env))
    best, best_off = -1.0, 0.0
    for i in range(steps):
        off = i / steps * p
        s = float(np.interp(np.arange(off, len(env) - 1, p), x, env).sum())
        if s > best:
            best, best_off = s, off
    return best, best_off / FPS


def refine_bpm(env, est, span=0.02, step=0.02):
    """The tempo near `est` (within `span`, in `step` BPM) whose phased grid collects the
    most onset energy. Autocorrelation alone is off by a few tenths of a BPM, which drifts
    a 3-minute grid by most of a beat."""
    import numpy as np
    cands = np.arange(est * (1 - span), est * (1 + span), step)
    scores = [_grid_energy(env, 60.0 / b, steps=16)[0] for b in cands]
    return float(cands[int(np.argmax(scores))])


def best_phase(env, period_s):
    """Offset (s) of the beat grid that collects the most onset energy."""
    return _grid_energy(env, period_s, steps=64)[1]


def beat_grid(path, bpm=None, offset=None, beats_per_bar=4, cache_dir=None):
    """{bpm, offset, period, beats[], downbeats[], duration} in music-file seconds.
    Cached by file content hash (plus any given bpm/offset)."""
    path = Path(path)
    sig = hashlib.sha256(path.read_bytes()).hexdigest()[:16] + f"|{bpm}|{offset}|{beats_per_bar}"
    cf = Path(cache_dir) / "beats.json" if cache_dir else None
    if cf and cf.exists():
        c = json.loads(cf.read_text())
        if c.get("sig") == sig:
            return c
    import numpy as np
    a = _load(path)
    env = onset_envelope(a)
    est = refine_bpm(env, estimate_bpm(env)) if bpm in (None, "auto") else float(bpm)
    tempo = est
    period = 60.0 / tempo
    off = float(offset) if offset not in (None, "auto") else best_phase(env, period)
    dur = len(a) / SR
    beats = list(np.round(np.arange(off, dur, period), 4))
    # downbeat: the beat phase (mod beats_per_bar) with the most onset energy
    idx = np.clip(np.round(np.array(beats) * FPS).astype(int), 0, len(env) - 1)
    strength = [float(env[idx[k::beats_per_bar]].sum()) for k in range(beats_per_bar)]
    k0 = int(np.argmax(strength))
    out = {"sig": sig, "bpm": round(tempo, 2), "bpm_estimated": round(est, 2), "period": round(period, 5),
           "offset": round(off, 4), "beats": [float(b) for b in beats],
           "downbeats": [float(b) for b in beats[k0::beats_per_bar]], "duration": round(dur, 3)}
    if cf:
        cf.write_text(json.dumps(out))
    return out
