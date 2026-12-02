"""AI mantra chant for the Shorts (Gemini text-to-speech, free tier).

Gemini speaks the god's mantra slowly, like a temple chant. The Short repeats that chant a few times
over the music, with a little temple echo and the music turned down underneath.
If text-to-speech fails for any reason, the Short is simply made without a voice (never fails the run).
"""
import os
import wave
from pathlib import Path

TTS_RATE = 24000  # Gemini TTS returns 24 kHz, 16-bit, mono PCM


def _prompt(mantra_te: str, mantra: str, deity_name: str) -> str:
    return (f"Chant this Hindu mantra for {deity_name} slowly and devotionally, in a calm, deep, "
            f"resonant voice like a priest in a temple at dawn. Stretch the vowels, pause gently at the "
            f"end. Say only the mantra, once, nothing else:\n{mantra_te}\n(pronounced: {mantra})")


def chant(mantra_te: str, mantra: str, deity_name: str, out: Path, voice_name: str = "Charon",
          log=print) -> Path | None:
    """Writes one recitation of the mantra to `out` (wav). Returns None if it couldn't be made."""
    if not os.getenv("GEMINI_API_KEY"):
        log("  (no GEMINI_API_KEY - Short without mantra chant)")
        return None
    try:
        from google import genai
        from google.genai import types

        import gemini_models
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        resp = gemini_models.generate(
            client, os.getenv("GEMINI_TTS_MODEL"), "tts", log=log, budget_minutes=8, max_models=4,
            contents=_prompt(mantra_te, mantra, deity_name),
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)))))
        pcm = b"".join(p.inline_data.data for p in resp.candidates[0].content.parts
                       if getattr(p, "inline_data", None) and p.inline_data.data)
        secs = len(pcm) / (TTS_RATE * 2)
        if not 0.8 <= secs <= 20:
            log(f"  ! mantra chant came out {secs:.1f}s long - Short without chant")
            return None
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(TTS_RATE)
            w.writeframes(pcm)
        log(f"  mantra chant ready ({secs:.1f}s, AI voice '{voice_name}')")
        return out
    except Exception as e:
        log(f"  ! mantra chant failed ({type(e).__name__}: {str(e)[:150]}) - Short without chant")
        return None
