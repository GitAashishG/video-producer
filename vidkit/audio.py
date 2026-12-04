"""Audio: concat narration + original ambient music + sidechain duck + stereo."""
from __future__ import annotations
from pathlib import Path

SR = 24000
CHORDS = {
    "Am":    [110.00, 164.81, 220.00, 261.63, 329.63],
    "Fmaj7": [174.61, 220.00, 261.63, 329.63],
    "C":     [130.81, 196.00, 261.63, 329.63, 392.00],
    "G":     [196.00, 246.94, 293.66, 392.00],
}
PROG = ["Am", "Fmaj7", "C", "G", "Am", "Fmaj7", "C", "G"]


def _note(freq, n):
    import numpy as np
    t = np.arange(n) / SR
    trem = 1.0 + 0.06 * np.sin(2*np.pi*0.13*t + freq)
    detune = 1.0 + 0.0015 * np.sin(2*np.pi*0.07*t)
    w = np.sin(2*np.pi*freq*detune*t) + 0.32*np.sin(2*np.pi*2*freq*t) + 0.12*np.sin(2*np.pi*3*freq*t)
    return (w * trem).astype(np.float32)


def _music(N):
    import numpy as np
    T = N / SR
    seg_len = T / len(PROG)
    xf = 1.6
    pad = np.zeros(N + SR, np.float32)
    for i, name in enumerate(PROG):
        start = int(i * seg_len * SR)
        dn = int((seg_len + xf) * SR)
        block = np.zeros(dn, np.float32)
        for f in CHORDS[name]:
            block += _note(f, dn)
        block /= len(CHORDS[name])
        env = np.ones(dn, np.float32); a = int(xf*SR)
        env[:a] = np.linspace(0, 1, a); env[-a:] = np.linspace(1, 0, a)
        block *= env
        end = min(start + dn, len(pad))
        pad[start:end] += block[:end-start]
    pad = pad[:N]
    t = np.arange(N) / SR
    shimmer = (0.10*np.sin(2*np.pi*659.25*t)*(0.5+0.5*np.sin(2*np.pi*0.05*t))
               + 0.08*np.sin(2*np.pi*987.77*t)*(0.5+0.5*np.sin(2*np.pi*0.037*t+1.0)))
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(N).astype(np.float32)
    air = np.zeros(N, np.float32); acc = 0.0
    for k in range(N):
        acc += 0.0008*(noise[k]-acc); air[k] = acc
    air *= 6.0
    music = np.tanh((pad + 0.5*shimmer + 0.25*air) * 0.8)
    music /= (np.max(np.abs(music)) or 1.0)
    music *= 0.5
    fin, fout = int(2.5*SR), int(3.5*SR)
    music[:fin] *= np.linspace(0, 1, fin)
    music[-fout:] *= np.linspace(1, 0, fout)
    return music


def _narration_track(narration_dir, order, durations, total_dur, sr):
    """Each segment's narration <id>.wav laid end to end at `sr`, padded (or trimmed, when a
    beat snap shortened the clip into its trailing silence) to the clip length, so the
    voice stays in sync with the video. Silent segments (no wav) become gaps."""
    import numpy as np, soundfile as sf
    nd = Path(narration_dir)
    durations = durations or {}
    chunks = []
    for sid in order:
        wav = nd / f"{sid}.wav"
        if wav.exists():
            a, r = sf.read(str(wav))
            if a.ndim > 1:
                a = a.mean(axis=1)
            if r != sr:
                a = np.interp(np.linspace(0, len(a), int(len(a)*sr/r), endpoint=False),
                              np.arange(len(a)), a)
        else:
            a = np.zeros(0, np.float32)
        want = int(round(durations.get(sid, 0) * sr))
        if len(a) < want:
            a = np.concatenate([a, np.zeros(want - len(a))])
        elif want and len(a) > want:
            a = a[:want]
        chunks.append(a.astype(np.float32))
    narr = np.concatenate(chunks) if chunks else np.zeros(int((total_dur or 1)*sr), np.float32)
    if total_dur:  # pad/trim narration to match video length exactly
        target = int(total_dur * sr)
        if len(narr) < target:
            narr = np.concatenate([narr, np.zeros(target-len(narr), np.float32)])
        else:
            narr = narr[:target]
    return narr


def build_mix_file(narration_dir, order, out_wav, music_wav, start=0.0, level=0.5, duck_db=8,
                   total_dur=None, durations=None, end_at=None, end="fade", beat=0.5, mutes=()):
    """Narration over a music file (48 kHz stereo). The bed is ducked by `duck_db` under
    speech with a frame envelope (10 ms frames, 15 ms attack, 250 ms release) and silenced
    over each (t0, t1) in `mutes` (80 ms ramps; the bed keeps its timeline, so it comes back
    on the grid). `end`: `cut` stops the music at `end_at` (60 ms fade), `hit` lets it ring
    for one beat after `end_at`, `fade` fades over the last 3.5 s of the video."""
    import numpy as np, soundfile as sf
    sr = 48000
    narr = _narration_track(narration_dir, order, durations, total_dur, sr)
    N = len(narr)
    m, r = sf.read(str(music_wav), dtype="float32", always_2d=True)
    if r != sr:
        raise ValueError(f"music bed must be {sr} Hz (got {r})")
    m = m[int(start * sr):]
    if m.shape[1] == 1:
        m = np.repeat(m, 2, axis=1)
    m = m[:, :2]
    if len(m) < N:
        m = np.concatenate([m, np.zeros((N - len(m), 2), np.float32)])
    m = m[:N] * level
    # duck under speech
    fr = sr // 100
    nf = (N + fr - 1) // fr
    rms = np.sqrt(np.add.reduceat(np.pad(narr, (0, nf * fr - N)) ** 2, np.arange(0, nf * fr, fr)) / fr)
    act = np.clip(rms / (np.percentile(rms[rms > 0], 90) + 1e-9 if (rms > 0).any() else 1), 0, 1)
    env = np.zeros(nf, np.float32); acc = 0.0
    att, rel = 1 - np.exp(-10 / 15), 1 - np.exp(-10 / 250)
    for k in range(nf):
        acc += (att if act[k] > acc else rel) * (act[k] - acc)
        env[k] = acc
    gain = 1.0 - (1 - 10 ** (-duck_db / 20)) * np.clip(env * 2.0, 0, 1)
    m *= np.repeat(gain, fr)[:N, None]
    ramp_n = int(0.08 * sr)
    for t0, t1 in mutes:
        a, b = max(0, int(t0 * sr)), min(N, int(t1 * sr))
        if b <= a:
            continue
        g = np.zeros(b - a, np.float32)
        k = min(ramp_n, (b - a) // 2)
        g[:k] = np.linspace(1, 0, k)
        g[len(g) - k:] = np.linspace(0, 1, k)
        m[a:b] *= g[:, None]
    # ending
    if end in ("cut", "hit") and end_at is not None:
        e0 = int(end_at * sr) if end == "cut" else int((end_at + beat) * sr)
        fl = int((0.06 if end == "cut" else beat) * sr)
        if e0 < N:
            ramp = np.linspace(1, 0, min(fl, N - e0))
            m[e0:e0 + len(ramp)] *= ramp[:, None]
            m[e0 + len(ramp):] = 0
    else:
        fl = min(N, int(3.5 * sr))
        m[N - fl:] *= np.linspace(1, 0, fl)[:, None]
    st = 0.92 * narr[:, None] + m
    pk = np.max(np.abs(st)) or 1.0
    if pk > 0.97:
        st *= 0.97 / pk
    sf.write(str(out_wav), st.astype(np.float32), sr)
    return round(N / sr, 3)


def build_mix(narration_dir, order, out_wav, music="ambient",
              base_level=0.42, duck_db=13, total_dur=None, durations=None):
    """Concatenate narration in `order` and add the synthesized, ducked stereo pad
    (or no music)."""
    import numpy as np, soundfile as sf
    narr = _narration_track(narration_dir, order, durations, total_dur, SR)
    N = len(narr)

    if music == "none":
        st = np.stack([narr, narr], axis=1)
    else:
        mus = _music(N)
        env = np.abs(narr); sm = np.zeros(N, np.float32); acc = 0.0; a = 1/(0.15*SR)
        for k in range(N):
            acc += a*(env[k]-acc); sm[k] = acc
        sm /= (np.max(sm) or 1.0)
        duck = 1.0 - (1 - 10**(-duck_db/20.0)) * np.clip(sm*3.0, 0, 1)
        mus *= duck
        d = int(0.011*SR)
        mus_r = np.concatenate([np.zeros(d, np.float32), mus[:-d]])
        L = 0.92*narr + base_level*mus
        R = 0.92*narr + base_level*mus_r
        st = np.stack([L, R], axis=1)
    pk = np.max(np.abs(st)) or 1.0
    if pk > 0.97:
        st *= 0.97/pk
    sf.write(str(out_wav), st.astype(np.float32), SR)
    return round(len(st)/SR, 3)
