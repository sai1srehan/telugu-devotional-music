"""AI mantra chant (Gemini text-to-speech, free tier).

Gemini speaks the god's mantra like a temple chant. To keep it from sounding like one clip on repeat,
it records several different takes (different delivery each time); video.chant_track then mixes them
in varying order, with varying pauses and loudness.
If text-to-speech fails for any reason, the videos are simply made without a voice (never fails the run).
"""
import os
import wave
from pathlib import Path

TTS_RATE = 24000  # Gemini TTS returns 24 kHz, 16-bit, mono PCM

STYLES = [
    "slowly and devotionally, in a calm, deep, resonant voice like a priest in a temple at dawn, "
    "stretching the vowels",
    "softly and gently, with quiet devotion, a little slower, like a prayer said close to the deity",
    "in a steady, rhythmic temple-chant style, warm and full voice, clear pronunciation",
]


def _prompt(style: str, mantra_te: str, mantra: str, deity_name: str) -> str:
    return (f"Chant this Hindu mantra for {deity_name} {style}. Pause gently at the end. "
            f"Say only the mantra, once, nothing else:\n{mantra_te}\n(pronounced: {mantra})")


def chants(mantra_te: str, mantra: str, deity_name: str, out_dir: Path, voice_name: str = "Charon",
           takes: int = 3, log=print) -> list[Path]:
    """Records up to `takes` different chants of the mantra (wav files). Empty list if none could be made."""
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
            if not made and i == 0 and "quota" in str(e).lower():
                break
    if not made:
        log("  ! no mantra chant could be made - videos without chant")
    elif len(made) == 1:
        log("  ! only 1 chant take - the chant will vary less (pauses/loudness still vary)")
    return made
