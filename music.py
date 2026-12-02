"""Makes the day's music for free.

1. Lyria RealTime (Google's experimental instrumental music model, via the Gemini API key).
   It streams music in real time, so 20 minutes of music takes about 20 minutes to record.
   The prompt changes gently between sections so the piece doesn't sound like one loop.
2. If Lyria isn't available (not free for your key, retired, quota, network), the offline synth
   in synth.py makes the music instead. Same result: an original instrumental nobody can claim.
"""
import asyncio
import os
import random
import wave
from pathlib import Path

import numpy as np

import synth

LYRIA_RATE, LYRIA_CH = 48000, 2


def _lyria_prompts(theme: dict, deity: dict, raga: str) -> list[list[tuple[str, float]]]:
    base = [(t, w) for t, w in theme["prompts"]]
    base += [(f"Carnatic raga {raga}", 0.7), (f"{deity['mood']} Hindu devotional atmosphere", 0.6)]
    return [
        base + [("gentle slow introduction, alapana", 0.8)],
        base,
        base + [("melodic, a little more movement", 0.6)],
        base + [("very calm, meditative, spacious", 0.8)],
    ]


async def _stream(model, sections, seconds, theme, log):
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options={"api_version": os.getenv("LYRIA_API_VERSION", "v1beta")})
    target = int(seconds * LYRIA_RATE) * LYRIA_CH * 2
    per_section = target // len(sections)
    buf = bytearray()

    def weighted(sec):
        return [types.WeightedPrompt(text=t, weight=w) for t, w in sec]

    cfg = dict(bpm=int(theme.get("bpm", 66)), temperature=1.0, guidance=4.0, density=0.35, brightness=0.45,
               mute_drums=not theme.get("drums", False))
    try:
        config = types.LiveMusicGenerationConfig(**cfg, music_generation_mode=types.MusicGenerationMode.QUALITY)
    except Exception:
        config = types.LiveMusicGenerationConfig(**cfg)

    async with client.aio.live.music.connect(model=model) as session:
        await session.set_weighted_prompts(prompts=weighted(sections[0]))
        await session.set_music_generation_config(config=config)
        await session.play()
        section, last_log, empty = 0, 0, 0
        receiver = session.receive().__aiter__()
        while len(buf) < target:
            # first audio can take a while; after that chunks arrive every second or so
            try:
                message = await asyncio.wait_for(receiver.__anext__(), timeout=90 if not buf else 45)
            except StopAsyncIteration:  # the SDK's receive() ends on an empty message; start reading again
                empty += 1
                if empty > 20:
                    raise RuntimeError("Lyria stream ended")
                receiver = session.receive().__aiter__()
                continue
            sc = getattr(message, "server_content", None)
            if getattr(message, "filtered_prompt", None):
                log(f"    Lyria skipped a prompt: {message.filtered_prompt}")
            if not sc or not sc.audio_chunks:
                continue
            for chunk in sc.audio_chunks:
                buf += chunk.data
            want = min(len(sections) - 1, len(buf) // max(1, per_section))
            if want != section:
                section = want
                await session.set_weighted_prompts(prompts=weighted(sections[section]))
            mins = len(buf) // (LYRIA_RATE * LYRIA_CH * 2 * 60)
            if mins != last_log:
                last_log = mins
                log(f"    Lyria: {mins}/{seconds // 60:.0f} min recorded")
        try:
            await session.stop()
        except Exception:
            pass
    return bytes(buf[:target - target % 4])


def _write_wav(pcm: bytes, out: Path):
    with wave.open(str(out), "wb") as w:
        w.setnchannels(LYRIA_CH)
        w.setsampwidth(2)
        w.setframerate(LYRIA_RATE)
        w.writeframes(pcm)


def _fade_ends(path: Path, seconds=4.0):
    with wave.open(str(path), "rb") as r:
        params = r.getparams()
        data = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).reshape(-1, params.nchannels).copy()
    n = min(len(data) // 2, int(seconds * params.framerate))
    ramp = np.linspace(0, 1, n)[:, None]
    data[:n] = (data[:n] * ramp).astype(np.int16)
    data[-n:] = (data[-n:] * ramp[::-1]).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(data.tobytes())


def check_audio(path: Path) -> str | None:
    """Returns a problem description, or None if the music is fine to publish."""
    with wave.open(str(path), "rb") as r:
        rate, ch = r.getframerate(), r.getnchannels()
        data = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).reshape(-1, ch).mean(axis=1)
    if len(data) < rate * 30:
        return "music is shorter than 30 seconds"
    win = rate * 5
    rms = np.array([np.sqrt(np.mean((data[i:i + win] / 32768.0) ** 2)) for i in range(0, len(data) - win, win)])
    silent = float(np.mean(rms < 0.004))
    if silent > 0.15:
        return f"{silent:.0%} of the music is silent"
    clipped = float(np.mean(np.abs(data) > 32000))
    if clipped > 0.01:
        return f"music is distorted ({clipped:.1%} clipped samples)"
    return None


def make_music(out: Path, seconds: float, theme: dict, deity: dict, raga: str, settings: dict,
               seed: int, log=print) -> tuple[Path, str]:
    """Returns (wav path, source name: 'lyria' or 'synth')."""
    source = os.getenv("MUSIC_SOURCE") or settings.get("music_source", "auto")
    if source in ("auto", "lyria") and os.getenv("GEMINI_API_KEY"):
        log("  recording music with Lyria RealTime (real time: this takes as long as the music)")
        try:
            pcm = asyncio.run(asyncio.wait_for(
                _stream(settings.get("lyria_model", "models/lyria-realtime-exp"),
                        _lyria_prompts(theme, deity, raga), seconds, theme, log),
                timeout=seconds * 2 + 300))
            _write_wav(pcm, out)
            _fade_ends(out)
            problem = check_audio(out)
            if not problem:
                return out, "lyria"
            log(f"  ! Lyria music not usable ({problem}) - using the offline synth instead")
        except Exception as e:
            log(f"  ! Lyria RealTime not available ({type(e).__name__}: {str(e)[:200]}) - using the offline synth")
        if source == "lyria":
            raise RuntimeError("music_source is 'lyria' but Lyria failed (see above)")

    synth.make(out, seconds, raga, theme.get("synth", "flute"), seed=seed,
               sa_hz=random.Random(seed).choice([130.8, 138.6, 146.8]), log=log)
    problem = check_audio(out)
    if problem:
        raise RuntimeError(f"Synth music failed the quality check: {problem}")
    return out, "synth"
