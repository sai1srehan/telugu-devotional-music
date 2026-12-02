"""Free, offline devotional instrumental: tanpura drone + flute or veena melody in a raga + temple bells.

No AI service and no samples, so there is nothing anyone can copyright-claim. It is the backup
when Lyria RealTime isn't available, and a fully free option on its own (music_source = "synth").

The melody is a random walk through the raga's notes, shaped like Carnatic alapana: phrases that
rise and fall, rest on Sa or Pa, glide between notes (meend) and add vibrato on long notes.
"""
import random
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, oaconvolve, sosfilt

SR = 44100

# Semitones above Sa. Pentatonic ragas sound good with a simple random walk.
RAGAS = {
    "Mohanam": [0, 2, 4, 7, 9],
    "Hamsadhwani": [0, 2, 4, 7, 11],
    "Shivaranjani": [0, 2, 3, 7, 9],
    "Hindolam": [0, 3, 5, 8, 10],
    "Revati": [0, 1, 5, 7, 10],
    "Madhyamavati": [0, 2, 5, 7, 10],
    "Abhogi": [0, 2, 3, 5, 9],
    "Kalyani": [0, 2, 4, 6, 7, 9, 11],
    "Bhupalam": [0, 1, 4, 7, 8],
}


def _hz(semitones, sa):
    return sa * 2 ** (np.asarray(semitones, dtype=np.float64) / 12)


# ---------- tanpura ----------

def _tanpura_pluck(freq, seconds, rng):
    t = np.arange(int(seconds * SR)) / SR
    out = np.zeros_like(t)
    for n in range(1, 16):
        f = freq * n
        if f > 9000:
            break
        # "jawari" buzz: upper harmonics swell a moment after the pluck
        swell = 1 + 0.8 * (n > 3) * np.sin(np.pi * np.clip(t / (0.6 + 0.08 * n), 0, 1))
        amp = (1 / n ** 0.9) * np.exp(-t / (5.5 - 0.15 * n)) * swell
        out += amp * np.sin(2 * np.pi * f * t * (1 + rng.uniform(-4e-4, 4e-4)) + rng.uniform(0, 6.28))
    out *= np.minimum(t / 0.01, 1)
    return out / 4


def _tanpura(total, sa, rng):
    """Pa - Sa' - Sa' - Sa, over and over, like a real tanpura (one channel per call)."""
    out = np.zeros(total, dtype=np.float32)
    cycle = [sa * 1.5 / 2, sa, sa, sa / 2]
    plucks = {round(f, 3): _tanpura_pluck(f, 7.0, rng).astype(np.float32) for f in set(cycle)}
    step = rng.uniform(1.15, 1.35)
    pos, i = 0.0, 0
    while True:
        start = int((pos + rng.uniform(-0.02, 0.02)) * SR)
        if start >= total:
            break
        w = plucks[round(cycle[i % 4], 3)] * rng.uniform(0.85, 1.0)
        end = min(total, max(0, start) + len(w))
        if start >= 0:
            out[start:end] += w[:end - start]
        pos += step
        i += 1
    return out


# ---------- melody ----------

def _phrase(scale, rng):
    """List of (semitone, seconds). Starts near Sa/Pa, wanders, ends on a resting note."""
    notes = sorted({s + 12 * o for o in (-1, 0, 1) for s in scale if -5 <= s + 12 * o <= 19})
    idx = min(range(len(notes)), key=lambda k: abs(notes[k] - rng.choice([0, 7, 12])))
    out = []
    for _ in range(rng.randint(4, 10)):
        idx = max(0, min(len(notes) - 1, idx + rng.choice([-2, -1, -1, 1, 1, 2, 0])))
        out.append([notes[idx], rng.choice([0.45, 0.6, 0.75, 1.0, 1.0, 1.5, 2.0])])
    rest_on = min((n for n in notes if n % 12 in (0, 7)), key=lambda n: abs(n - out[-1][0]))
    out.append([rest_on, rng.uniform(2.5, 4.5)])
    return out


def _contour(phrase, sa, rng):
    """Frequency per sample with glides (meend) and vibrato on long notes."""
    pieces = []
    prev = None
    for semi, dur in phrase:
        n = int(dur * SR)
        target = semi
        seg = np.full(n, float(target))
        if prev is not None:
            g = min(n // 2, int(rng.uniform(0.07, 0.16) * SR))
            x = np.linspace(0, 1, g)
            seg[:g] = prev + (target - prev) * (x * x * (3 - 2 * x))
        if dur >= 1.0:
            t = np.arange(n) / SR
            depth = 0.18 * np.clip((t - 0.35) / 0.5, 0, 1)
            seg += depth * np.sin(2 * np.pi * rng.uniform(4.5, 5.8) * t)
        pieces.append(seg)
        prev = target
    return _hz(np.concatenate(pieces), sa)


def _flute(phrase, sa, rng):
    f = _contour(phrase, sa, rng)
    phase = 2 * np.pi * np.cumsum(f) / SR
    tone = np.sin(phase) + 0.22 * np.sin(2 * phase) + 0.07 * np.sin(3 * phase)
    n = len(f)
    t = np.arange(n) / SR
    env = np.minimum(t / 0.12, 1) * np.minimum((n - np.arange(n)) / (0.6 * SR), 1)
    env *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.3 * t + rng.uniform(0, 6))  # breath swells
    # note re-articulation: small dip at each note start
    pos = 0
    for _, dur in phrase[:-1]:
        pos += int(dur * SR)
        if pos < n:
            w = min(int(0.05 * SR), n - pos)
            env[pos:pos + w] *= np.linspace(0.6, 1, w)
    breath = sosfilt(butter(2, [700, 4000], "bandpass", fs=SR, output="sos"), np.random.default_rng(rng.randint(0, 9999)).standard_normal(n))
    return (tone * 0.9 + breath * 0.05) * env


def _veena(phrase, sa, rng):
    f = _contour(phrase, sa, rng)
    phase = 2 * np.pi * np.cumsum(f) / SR
    n = len(f)
    out = np.zeros(n)
    # a new pluck on every note; the pitch keeps gliding while the string rings (gamaka)
    starts, pos = [], 0
    for _, dur in phrase:
        starts.append(pos)
        pos += int(dur * SR)
    since = np.zeros(n)
    for s in starts:
        since[s:] = np.arange(n - s) / SR
    for h in range(1, 9):
        out += (1 / h ** 1.1) * np.exp(-since * (0.9 + 0.55 * h)) * np.sin(h * phase)
    attack = np.minimum(since / 0.004, 1)
    return out * attack * np.minimum((n - np.arange(n)) / (0.3 * SR), 1) * 0.8


# ---------- bells ----------

def _bell(rng, base=None):
    base = base or rng.uniform(650, 1100)
    t = np.arange(int(6 * SR)) / SR
    out = np.zeros_like(t)
    for ratio, amp, decay in [(0.5, 0.5, 3.5), (1.0, 1.0, 2.8), (1.19, 0.5, 2.2), (1.56, 0.35, 1.8),
                              (2.0, 0.4, 1.5), (2.74, 0.25, 1.1), (3.76, 0.15, 0.8), (4.07, 0.1, 0.6)]:
        out += amp * np.exp(-t / decay) * np.sin(2 * np.pi * base * ratio * t + rng.uniform(0, 6))
    return out * np.minimum(t / 0.002, 1) / 3


# ---------- mixing ----------

def _reverb_ir(seconds, rng_seed):
    g = np.random.default_rng(rng_seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    sos = butter(2, 5000, "lowpass", fs=SR, output="sos")
    return [sosfilt(sos, g.standard_normal(n)) * np.exp(-t * 6.9 / seconds) * 0.02 for _ in range(2)]


def _place(buf, start, w, gain=1.0):
    if start >= len(buf):
        return
    end = min(len(buf), start + len(w))
    buf[start:end] += (w[:end - start] * gain).astype(np.float32)


def make(out: Path, seconds: float, raga: str, instrument: str = "flute", seed: int | None = None,
         sa_hz: float = 138.6, log=print) -> Path:
    """Writes a stereo 44.1 kHz WAV. instrument: 'flute' or 'veena'."""
    rng = random.Random(seed)
    scale = RAGAS.get(raga, RAGAS["Mohanam"])
    total = int(seconds * SR)
    log(f"  making {seconds / 60:.0f} min of {instrument} in raga {raga} (offline synth)")

    left = _tanpura(total, sa_hz, rng) * 0.33
    right = _tanpura(total, sa_hz, random.Random(rng.random())) * 0.33
    melody = np.zeros(total, dtype=np.float32)
    bells = np.zeros(total, dtype=np.float32)

    voice = _veena if instrument == "veena" else _flute
    lead_sa = sa_hz * 2 if instrument == "veena" else sa_hz * 4
    pos = rng.uniform(6, 10)  # let the drone settle first
    _place(bells, int(1.0 * SR), _bell(rng, 820), 0.5)
    while pos < seconds - 8:
        ph = _phrase(scale, rng)
        w = voice(ph, lead_sa, rng)
        _place(melody, int(pos * SR), w, rng.uniform(0.75, 1.0))
        pos += len(w) / SR + rng.uniform(1.2, 4.0)
        if rng.random() < 0.18:
            _place(bells, int((pos - 0.8) * SR), _bell(rng), rng.uniform(0.25, 0.5))
        if rng.random() < 0.12:  # now and then a longer drone-only pause
            pos += rng.uniform(4, 8)

    # reverb on melody + bells, done in blocks to keep memory low
    dry = melody * 0.5 + bells * 0.35
    irs = _reverb_ir(2.8, rng.randint(0, 10_000))
    wet = [np.zeros(total, dtype=np.float32), np.zeros(total, dtype=np.float32)]
    block = 30 * SR
    for b in range(0, total, block):
        chunk = dry[b:b + block].astype(np.float64)
        for c in range(2):
            y = oaconvolve(chunk, irs[c])
            end = min(total, b + len(y))
            wet[c][b:end] += y[:end - b].astype(np.float32)
    left += dry * 0.85 + wet[0] * 0.9
    right += dry * 0.85 + wet[1] * 0.9

    # fade in/out, normalise, soft limit
    fade = int(4 * SR)
    ramp = np.linspace(0, 1, fade, dtype=np.float32)
    for ch in (left, right):
        ch[:fade] *= ramp
        ch[-fade:] *= ramp[::-1]
    peak = max(np.abs(left).max(), np.abs(right).max(), 1e-6)
    scale_to = 0.89 / peak
    out = Path(out)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        for b in range(0, total, block):
            l = np.tanh(left[b:b + block] * scale_to * 1.1) / np.tanh(1.1)
            r = np.tanh(right[b:b + block] * scale_to * 1.1) / np.tanh(1.1)
            frames = np.empty(2 * len(l), dtype=np.int16)
            frames[0::2] = (l * 32000).astype(np.int16)
            frames[1::2] = (r * 32000).astype(np.int16)
            w.writeframes(frames.tobytes())
    return out


if __name__ == "__main__":
    import sys
    make(Path(sys.argv[1] if len(sys.argv) > 1 else "test.wav"), 60, "Mohanam",
         sys.argv[2] if len(sys.argv) > 2 else "flute", seed=1)
