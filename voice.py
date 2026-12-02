"""AI mantra chant (text-to-speech).

Engines (settings.json -> chant.engine):
  * "edge"   - Microsoft Edge's free Telugu neural voices (te-IN-MohanNeural / te-IN-ShrutiNeural), no key.
               Not an official API, so it could stop working one day; the run then stops (chant is required).
  * "gemini" - Gemini text-to-speech, only if your Gemini key has a TTS model (free keys currently don't).

The voice speaks the god's mantra like a temple chant. To keep it from sounding like one clip on repeat,
it records several different takes (different delivery each time); video.chant_track then mixes them
in varying order, with varying pauses and loudness.
If no take can be made, main.py stops the run (settings: chant.required) instead of posting without the chant.
"""
import os
import wave
from pathlib import Path

TTS_RATE = 24000  # Gemini TTS returns 24 kHz, 16-bit, mono PCM

STYLES = [
    "Chant slowly and devotionally, in a deep calm voice, like a temple priest",
    "Chant softly and gently, with quiet devotion",
    "Chant in a steady rhythmic temple style, with a warm full voice",
]


def _prompt(style: str, mantra_te: str, mantra: str, deity_name: str) -> str:
    # Google's documented TTS format "<how to say it>: <text>". Longer instructions can make the speech
    # model refuse with "Model tried to generate text", so keep it this short.
    return f"{style}: {mantra_te}"


# edge: (speed, pitch) per take - slow and deep, a bit softer, slowest and deepest
EDGE_TAKES = [("-35%", "-6Hz"), ("-28%", "-3Hz"), ("-42%", "-9Hz")]


def _edge(mantra_te: str, out_dir: Path, voice_name: str, takes: int, log) -> list[Path]:
    import asyncio

    import edge_tts

    from media import duration, ffmpeg
    made = []
    for i, (rate, pitch) in enumerate(EDGE_TAKES[:max(1, takes)]):
        mp3, wav_out = out_dir / f"chant_{i + 1}.mp3", out_dir / f"chant_{i + 1}.wav"
        try:
            asyncio.run(asyncio.wait_for(
                edge_tts.Communicate(mantra_te, voice_name, rate=rate, pitch=pitch).save(str(mp3)), timeout=60))
            # 24 kHz mono wav with a short silence at both ends (what video.chant_track expects)
            ffmpeg(["-i", mp3, "-af", "adelay=150,apad=pad_dur=0.4", "-ac", 1, "-ar", TTS_RATE, wav_out])
            secs = duration(wav_out)
            if not 0.8 <= secs <= 20:
                log(f"  ! chant take {i + 1} came out {secs:.1f}s long - skipped")
                continue
            made.append(wav_out)
            log(f"  chant take {i + 1} ready ({secs:.1f}s, voice {voice_name})")
        except Exception as e:
            log(f"  ! chant take {i + 1} failed ({type(e).__name__}: {str(e)[:150]})")
    return made


def chants(mantra_te: str, mantra: str, deity_name: str, out_dir: Path, voice_name: str = "te-IN-MohanNeural",
           takes: int = 3, log=print, engine: str = "edge") -> list[Path]:
    """Records up to `takes` different chants of the mantra (wav files). Empty list if none could be made."""
    if engine == "edge":
        out_dir.mkdir(parents=True, exist_ok=True)
        made = _edge(mantra_te, out_dir, voice_name, takes, log)
        if not made:
            log("  ! no mantra chant could be made - videos without chant")
        return made
    if not os.getenv("GEMINI_API_KEY"):
        log("  (no GEMINI_API_KEY - videos without mantra chant)")
        return []
    try:
        from google import genai
        from google.genai import types

        import gemini_models
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    except Exception as e:
        log(f"  ! mantra chant unavailable ({type(e).__name__}: {str(e)[:150]}) - videos without chant")
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for i, style in enumerate(STYLES[:max(1, takes)]):
        try:
            resp = gemini_models.generate(
                client, os.getenv("GEMINI_TTS_MODEL"), "tts", log=log, budget_minutes=5, max_models=4,
                contents=_prompt(style, mantra_te, mantra, deity_name),
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)))))
            pcm = b"".join(p.inline_data.data for p in resp.candidates[0].content.parts
                           if getattr(p, "inline_data", None) and p.inline_data.data)
            secs = len(pcm) / (TTS_RATE * 2)
            if not 0.8 <= secs <= 20:
                log(f"  ! chant take {i + 1} came out {secs:.1f}s long - skipped")
                continue
            out = out_dir / f"chant_{i + 1}.wav"
            with wave.open(str(out), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(TTS_RATE)
                w.writeframes(pcm)
            made.append(out)
            log(f"  chant take {i + 1} ready ({secs:.1f}s)")
        except Exception as e:
            log(f"  ! chant take {i + 1} failed ({type(e).__name__}: {str(e)[:150]})")
            if not made and i == 0 and any(x in str(e).lower() for x in ("quota", "no gemini")):
                break
    if not made:
        log("  ! no mantra chant could be made - videos without chant")
    elif len(made) == 1:
        log("  ! only 1 chant take - the chant will vary less (pauses/loudness still vary)")
    return made
