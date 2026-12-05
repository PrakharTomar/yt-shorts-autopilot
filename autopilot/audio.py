"""Sound design: background music, sound effects and the final mix.

Everything here is synthesized with numpy, so there is no copyright risk
and nothing to download. If you drop your own tracks (for example from the
YouTube Audio Library) into music/, one of those is used instead of the
generated bed.
"""
from __future__ import annotations

import hashlib
import random
import subprocess
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parent.parent
MUSIC_DIR = ROOT / "music"


# ---------------------------------------------------------------- utilities
def _decode(path: Path) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64)


def _write_wav(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1).astype(np.float32)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ac", "1", "-ar", str(SR), "-i", "-", str(path)],
        input=x.tobytes(), check=True,
    )


def _lowpass(x: np.ndarray, cutoff) -> np.ndarray:
    """One-pole lowpass; cutoff may be a scalar or an array (sweeps)."""
    cutoff = np.broadcast_to(np.asarray(cutoff, dtype=np.float64), x.shape)
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):  # short buffers only (sfx); music uses _lp_fast
        acc = (1 - a[i]) * x[i] + a[i] * acc
        y[i] = acc
    return y


def _lp_fast(x: np.ndarray, cutoff: float) -> np.ndarray:
    from scipy.signal import lfilter  # optional speedup
    a = np.exp(-2 * np.pi * cutoff / SR)
    return lfilter([1 - a], [1, -a], x)


def _lp(x, cutoff):
    try:
        return _lp_fast(x, float(cutoff))
    except Exception:
        return _lowpass(x, cutoff)


def _env(n, attack, release_shape=6.0):
    t = np.linspace(0, 1, n)
    a = max(1, int(attack * SR))
    e = np.exp(-release_shape * t)
    e[:a] *= np.linspace(0, 1, a)
    return e


def _t(dur):
    return np.arange(int(dur * SR)) / SR


# ---------------------------------------------------------------- sfx
def _noise(n, seed):
    return np.random.default_rng(seed).uniform(-1, 1, n)


def sfx_whoosh(seed=1, dur=0.5):
    n = int(dur * SR)
    t = np.linspace(0, 1, n)
    sweep = 300 + 5200 * np.sin(np.pi * t) ** 2
    x = _lowpass(_noise(n, seed), sweep) - _lowpass(_noise(n, seed), sweep * 0.25)
    return x * np.sin(np.pi * t) ** 1.5 * 1.6


def sfx_swipe(seed=2):
    n = int(0.22 * SR)
    t = np.linspace(0, 1, n)
    x = _lowpass(_noise(n, seed), 1500 + 9000 * t)
    return x * np.sin(np.pi * t) * 1.4


def sfx_pop():
    t = _t(0.12)
    f = 1000 * np.exp(-t * 35) + 180
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 38) * 0.9


def sfx_click(seed=3):
    t = _t(0.03)
    return (np.sin(2 * np.pi * 2400 * t) * 0.6 + _noise(len(t), seed) * 0.4) * np.exp(-t * 220)


def sfx_tick():
    t = _t(0.02)
    return np.sin(2 * np.pi * 3200 * t) * np.exp(-t * 300) * 0.6


def sfx_ding(base=1320.0):
    t = _t(1.3)
    x = sum(a * np.sin(2 * np.pi * base * m * t) * np.exp(-t * d)
            for m, a, d in [(1, 0.6, 4), (2.76, 0.25, 7), (5.4, 0.12, 11), (8.93, 0.05, 15)])
    return x * 0.8


def sfx_boom(seed=4):
    t = _t(1.0)
    f = 48 + 90 * np.exp(-t * 18)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4.5)
    thump = _lowpass(_noise(len(t), seed), 400) * np.exp(-t * 25) * 2
    return np.tanh((body + thump) * 1.6) * 0.95


def sfx_riser(seed=5, dur=1.0):
    t = _t(dur)
    p = t / dur
    f = 180 + 1100 * p ** 2
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.3
    hiss = _lowpass(_noise(len(t), seed), 800 + 8000 * p) * 0.7
    return (tone + hiss) * p ** 2


def sfx_glitch(seed=6):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(9):
        n = int(rng.uniform(0.015, 0.04) * SR)
        f = rng.uniform(150, 1600)
        sq = np.sign(np.sin(2 * np.pi * f * np.arange(n) / SR)) * rng.uniform(0.2, 0.5)
        out.append(sq if rng.random() > 0.3 else np.zeros(n))
    return np.concatenate(out)


def sfx_cash():
    a = sfx_ding(2093.0) * 0.7
    b = sfx_ding(2637.0) * 0.7
    out = np.zeros(len(a) + int(0.09 * SR))
    out[: len(a)] += a
    out[int(0.09 * SR):] += b
    sh = _lowpass(_noise(int(0.25 * SR), 9), 9000) * np.exp(-_t(0.25) * 14) * 0.4
    out[: len(sh)] += sh
    return out


SFX = {
    "whoosh": sfx_whoosh, "swipe": sfx_swipe, "pop": sfx_pop, "click": sfx_click, "tick": sfx_tick,
    "ding": sfx_ding, "boom": sfx_boom, "riser": sfx_riser, "glitch": sfx_glitch, "cash": sfx_cash,
}


# ---------------------------------------------------------------- music
NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def _freq(name: str, octave: int) -> float:
    return 440.0 * 2 ** ((NOTE[name] + 12 * (octave + 1) - 69) / 12)


CHORDS = {  # mood -> progression of (root, quality)
    "curious": [("A", "m"), ("F", ""), ("C", ""), ("G", "")],
    "tense": [("D", "m"), ("A#", ""), ("G", "m"), ("A", "")],
    "upbeat": [("C", ""), ("G", ""), ("A", "m"), ("F", "")],
    "dark": [("E", "m"), ("C", ""), ("A", "m"), ("B", "m")],
    "inspiring": [("F", ""), ("C", ""), ("G", ""), ("A", "m")],
}


def _chord_freqs(root, quality, octave=3):
    third = 3 if quality == "m" else 4
    r = NOTE[root]
    names = list(NOTE)
    return [_freq(names[(r + iv) % 12], octave + (r + iv) // 12) for iv in (0, third, 7, 12)]


def generate_music(duration: float, mood: str = "curious", bpm: int = 96, seed: int = 0) -> np.ndarray:
    prog = CHORDS.get(mood, CHORDS["curious"])
    beat = 60 / bpm
    bar = beat * 4
    n = int((duration + 1) * SR)
    out = np.zeros(n)
    rng = np.random.default_rng(seed)
    # pad
    for b in range(int(np.ceil(duration / bar)) + 1):
        root, q = prog[b % len(prog)]
        s = int(b * bar * SR)
        if s >= n:
            break
        seg_n = int(bar * 1.15 * SR)
        t = np.arange(seg_n) / SR
        seg = np.zeros(seg_n)
        for f in _chord_freqs(root, q):
            for det in (-0.12, 0.12):
                ff = f * 2 ** (det / 12)
                seg += sum(np.sin(2 * np.pi * ff * k * t) / k for k in (1, 2, 3, 4)) * 0.05
        env = np.minimum(1, t / 0.6) * np.minimum(1, (bar * 1.15 - t) / 0.5)
        seg = _lp(seg * env, 1400)
        e = min(n, s + seg_n)
        out[s:e] += seg[: e - s]
    # bass + kick + hats
    for k in range(int(duration / beat) + 2):
        s = int(k * beat * SR)
        if s >= n:
            break
        root, q = prog[int(k // 4) % len(prog)]
        t = _t(beat * 0.9)
        bass = np.tanh(np.sin(2 * np.pi * _freq(root, 1) * t) * 2.2) * np.exp(-t * 3) * 0.22
        if k % 2 == 0:
            kf = 45 + 70 * np.exp(-t * 30)
            bass += np.sin(2 * np.pi * np.cumsum(kf) / SR) * np.exp(-t * 9) * 0.35
        e = min(n, s + len(t))
        out[s:e] += bass[: e - s]
        for half in (0, 0.5):
            hs = int((k + half) * beat * SR)
            ht = _t(0.05)
            hat = np.diff(np.concatenate([[0], rng.uniform(-1, 1, len(ht))])) * np.exp(-ht * 90) * (0.05 if half else 0.03)
            he = min(n, hs + len(ht))
            if hs < n:
                out[hs:he] += hat[: he - hs]
    out = out[: int(duration * SR)]
    # fade in/out
    f = int(0.4 * SR)
    out[:f] *= np.linspace(0, 1, f)
    out[-int(0.8 * SR):] *= np.linspace(1, 0, int(0.8 * SR))
    return out / (np.max(np.abs(out)) + 1e-9)


def pick_music(duration: float, mood: str, seed: int) -> np.ndarray:
    tracks = sorted(p for p in MUSIC_DIR.glob("*") if p.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"})
    tagged = [p for p in tracks if mood.lower() in p.stem.lower()]
    pool = tagged or tracks
    if pool:
        track = random.Random(seed).choice(pool)
        x = _decode(track)
        if len(x) < duration * SR:
            x = np.tile(x, int(np.ceil(duration * SR / len(x))))
        x = x[: int(duration * SR)]
        f = int(0.8 * SR)
        x[-f:] *= np.linspace(1, 0, f)
        return x / (np.max(np.abs(x)) + 1e-9)
    return generate_music(duration, mood, seed=seed)


# ---------------------------------------------------------------- mix
def mix(voice_path: Path | None, duration: float, sfx_cues: list[dict], mood: str, out_wav: Path,
        music_level: float = 0.16, seed_text: str = "") -> Path:
    n = int(duration * SR)
    seed = int(hashlib.md5(seed_text.encode()).hexdigest()[:8], 16)
    voice = np.zeros(n)
    if voice_path:
        v = _decode(voice_path)[:n]
        voice[: len(v)] = v

    music = pick_music(duration, mood, seed)[:n]
    music = np.pad(music, (0, n - len(music)))
    # duck music under the voice
    win = int(0.05 * SR)
    env = np.sqrt(np.convolve(voice ** 2, np.ones(win) / win, mode="same"))
    env = env / (env.max() + 1e-9)
    duck = 1 - 0.55 * np.clip(env * 3, 0, 1)
    duck = np.convolve(duck, np.ones(int(0.15 * SR)) / int(0.15 * SR), mode="same")
    music = music * music_level * duck

    fx = np.zeros(n)
    cache = {}
    for cue in sfx_cues[:60]:
        kind = cue.get("type")
        if kind not in SFX:
            continue
        if kind not in cache:
            cache[kind] = SFX[kind]()
        s = cache[kind]
        start = int(float(cue.get("t", 0)) * SR)
        if start >= n:
            continue
        end = min(n, start + len(s))
        fx[start:end] += s[: end - start] * 0.32 * float(cue.get("gain", 1))

    out = voice * 0.95 + music + fx
    out = out / max(1.0, np.max(np.abs(out)) / 0.95)
    _write_wav(out_wav, out)
    return out_wav


def mux(video: Path, audio_wav: Path, out_mp4: Path) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio_wav),
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-shortest", "-movflags", "+faststart", str(out_mp4)],
        check=True,
    )
    return out_mp4
