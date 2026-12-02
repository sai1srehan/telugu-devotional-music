"""Title, description and tags for each video (Gemini, free tier), with a plain template as backup.

Monetization rules baked into the prompt: honest titles (it's instrumental - never claims singing,
lyrics or a famous singer), no miracle/money promises, real information about the god and the day
so every description is different and useful, and an AI disclosure added by code (not left to Gemini).
"""
import os
import re

from pydantic import BaseModel


class Meta(BaseModel):
    title: str
    description: str
    tags: list[str]
    short_title: str
    short_description: str
    hashtags: list[str] = []


def _audio_facts(info: dict) -> str:
    if info.get("chant"):
        return (f"- Voice: the mantra \"{info['mantra']}\" is chanted by an AI voice ({info.get('chant_reps', 4)} "
                f"times every {info.get('chant_every', 3)} minutes) over the instrumental music. "
                "No singing, NO lyrics, NO singer, not a song.")
    return "- There are NO vocals, NO lyrics, NO chanting, NO singer. Pure instrumental."


def _title_rule(info: dict) -> str:
    if info.get("chant"):
        return ("Must include the god's name, the instrument, the duration and the word \"Mantra\".\n"
                "   Never say song, lyrics, vocals, singer names or movie names.")
    return ("Must include the god's name, the instrument, the duration and the word \"Instrumental\" or "
            "\"Music\".\n   Never say song, lyrics, chanting, mantra chanting, vocals, singer names or movie names.")


def _prompt(info: dict) -> str:
    occasion = f"{info['festival']} special" if info.get("festival") else f"{info['weekday'].title()} special"
    kind = "INSTRUMENTAL music + mantra chant" if info.get("chant") else "INSTRUMENTAL music"
    return f"""You write YouTube metadata for a Telugu devotional {kind} channel.

Today's video:
- God: {info['deity_name']} ({info['deity_te']}), mantra shown on screen: {info['mantra']} / {info['mantra_te']}
- Occasion: {occasion} (upload date {info['date']}, {info['weekday']})
- Music: {info['minutes']:.0f} minutes, {info['theme_label']} instrumental, Carnatic raga {info['raga']}, mood: {info['mood']}
{_audio_facts(info)}

Write:
1. title: max 95 characters. Mix Telugu script and English like popular Telugu devotional channels,
   e.g. "<Occasion> | <Telugu mantra or god name> | <God> <Instrument> Music <N> Hour | Peaceful Devotional".
   {_title_rule(info)}
2. description: 120-220 words. First 2 lines are the hook (shown in search). Then a short Telugu paragraph
   on why devotees worship {info['deity_name']} on this day/occasion (well-known traditional facts only),
   then an English paragraph with the same idea, then "Best for:" with 3-4 uses (morning puja, meditation,
   study, sleep...), then one line about raga {info['raga']}. No hashtags, no links, no emojis spam (max 3),
   no promises like "listen and get money/cure/blessings guaranteed".
3. tags: 15-20 search phrases people really type (Telugu and English), e.g. "{info['deity_name']} songs telugu",
   "devotional instrumental", "{info['theme_label'].lower()} music for meditation".
4. short_title: max 80 characters for a 1-minute vertical Short, ends with " #shorts".
5. short_description: 1-2 lines inviting viewers to the full video (the link is added automatically).
6. hashtags: 10-12 hashtags that Telugu/Indian devotees really search and follow on YouTube right now for
   this god, this day/occasion (and the current Hindu month/festival season around {info['date']}, e.g.
   #KarthikaMasam, #Shivaratri, #Dhanurmasam when it applies), and devotional/meditation music. Mix English
   and Telugu-in-English words. The 3 most searched first (they show above the title). Each starts with #,
   no spaces, no misleading tags (no singer/movie names, no #lyrics).
"""


def _fallback(info: dict) -> Meta:
    occ = info.get("festival") or f"{info['weekday'].title()} Special"
    hrs = f"{info['minutes'] / 60:g} Hour" if info["minutes"] >= 60 else f"{info['minutes']:.0f} Min"
    end = "Mantra & Instrumental" if info.get("chant") else "Instrumental"
    title = f"{occ} | {info['mantra_te']} | {info['deity_name']} {info['theme_label']} Music {hrs} | {end}"
    desc = (f"{info['mantra']} - peaceful {info['theme_label'].lower()} instrumental for {info['deity_name']}.\n"
            f"{info['minutes']:.0f} minutes of calm devotional music in raga {info['raga']}.\n\n"
            f"{info['deity_te']} భక్తులందరికీ ఈ ప్రశాంతమైన సంగీతం.\n\n"
            "Best for: morning puja, meditation, study, sleep.")
    tags = [f"{info['deity_name']} songs telugu", f"{info['deity_name']} devotional", "telugu devotional",
            "devotional instrumental", f"{info['theme_label'].lower()} music", "bhakti songs telugu",
            "meditation music", f"raga {info['raga'].lower()}", info["mantra"].lower(), "peaceful music"]
    return Meta(title=title[:100], description=desc, tags=tags,
                short_title=f"{info['mantra']} | {info['deity_name']} {info['theme_label']} #shorts"[:100],
                short_description=f"{info['mantra']} 🙏 Full {info['minutes']:.0f} minute video:")


def write(info: dict, log=print) -> Meta:
    if not os.getenv("GEMINI_API_KEY"):
        log("  (no GEMINI_API_KEY - using the plain title template)")
        return _fallback(info)
    try:
        from google import genai
        from google.genai import types

        import gemini_models
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        resp = gemini_models.generate(client, os.getenv("GEMINI_MODEL"), "text", log=log, budget_minutes=15,
                                      contents=_prompt(info), config=types.GenerateContentConfig(
                                          response_mime_type="application/json", response_schema=Meta,
                                          temperature=0.9))
        meta = Meta.model_validate_json(resp.text)
        banned = ("lyrics", "vocal", "singer", "song by") + (() if info.get("chant") else ("chanting",))
        if any(b in meta.title.lower() for b in banned) or len(meta.title) > 100:
            log(f"  ! Gemini title broke the rules ({meta.title!r}) - using the template title")
            meta.title = _fallback(info).title
        return meta
    except Exception as e:
        log(f"  ! Gemini metadata failed ({type(e).__name__}: {str(e)[:150]}) - using the template")
        return _fallback(info)


def hashtags(meta: "Meta", info: dict, channel_tags: list[str], limit: int = 15) -> list[str]:
    """Gemini's hashtags + safe defaults + the channel's own, cleaned and de-duplicated.
    YouTube ignores ALL hashtags on a video that has more than 60, so we keep it to `limit`."""
    god = info["deity_name"].replace("Lord ", "").replace("Goddess ", "")
    defaults = [info["mantra"], god, f"{info['weekday'].title()}Special", "DevotionalMusic", "TeluguBhakti"]
    banned = ("lyric", "song", "singer", "movie", "dj")
    out, seen = [], set()
    for t in list(meta.hashtags) + defaults + list(channel_tags):
        t = "#" + re.sub(r"[^\w]", "", str(t).lstrip("#"))
        if len(t) < 3 or t.lower() in seen or any(b in t.lower() for b in banned):
            continue
        seen.add(t.lower())
        out.append(t)
    return out[:limit]


def footer(info: dict, music_source: str, credits: list[str], hashtags: list[str], channel: str) -> str:
    made = ("Google Lyria (AI music model)" if music_source == "lyria"
            else "our own music software (algorithmic composition)")
    lines = ["", "━━━━━━━━━━━━━━━━━━",
             f"🎵 Music: original instrumental in raga {info['raga']}, created with {made}. "
             "No copyrighted songs are used.",
             "ℹ️ This video contains AI-generated / synthetic music and was produced with automated tools.",
             *([f"🎙️ The mantra chant ({info['mantra']}) is an AI-generated voice (text-to-speech)."]
               if info.get("chant") else []),
             "", "🖼️ Images:"]
    lines += [f"• {c}" for c in credits] or ["• Pixabay / Wikimedia Commons (public domain)"]
    if channel:
        lines += ["", f"🔔 Subscribe to {channel} for daily devotional music."]
    lines += ["", " ".join(hashtags)]
    return "\n".join(lines)
