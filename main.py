"""Daily Telugu devotional instrumental video: pick the god -> music -> images -> video + Short -> YouTube.

  python main.py                      today's video (India date), uploaded
  python main.py --test --no-upload   quick 3-minute test, nothing uploaded
  python main.py --deity shiva --theme veena --music synth --no-upload
"""
import argparse
import json
import math
import os
import random
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import images as image_mod
import music as music_mod
import video
import voice
import writer
import youtube_upload
from media import duration

ROOT = Path(__file__).parent
OUT = ROOT / "output"
HISTORY = OUT / "history.json"
IST = timezone(timedelta(hours=5, minutes=30))
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def log(msg):
    print(msg, flush=True)


def load_history():
    if HISTORY.exists():
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    return {"videos": [], "playlists": {}}


def recent(history, day: date, days: int):
    cutoff = (day - timedelta(days=days)).isoformat()
    return [v for v in history["videos"] if v["date"] >= cutoff]


def choose(day: date, history, settings, args):
    """Which god, instrument and raga. Never repeats the same combination within avoid_repeat_days."""
    gods = load("deities.json")
    themes = {k: v for k, v in load("themes.json").items() if not k.startswith("_")}
    festival = load("festivals.json").get("dates", {}).get(day.isoformat())
    weekday = WEEKDAYS[day.weekday()]
    if args.deity:
        key = args.deity
    elif festival:
        key = festival["deity"]
    else:
        options = gods["weekdays"][weekday]
        key = options[day.isocalendar()[1] % len(options)]
    deity = gods["deities"][key]

    rng = random.Random(day.toordinal())
    past = recent(history, day, settings.get("avoid_repeat_days", 21))
    if args.theme:
        theme_key = args.theme
    else:
        used_here = {v["theme"] for v in past if v["deity"] == key}
        last_use = {t: max([v["date"] for v in history["videos"] if v["theme"] == t] or [""]) for t in themes}
        fresh = [t for t in themes if t not in used_here] or list(themes)
        rng.shuffle(fresh)
        theme_key = min(fresh, key=lambda t: last_use[t])  # least recently used instrument overall
    ragas = deity["ragas"]
    last_raga = {r: max([v["date"] for v in history["videos"] if v["deity"] == key and v["raga"] == r] or [""])
                 for r in ragas}
    raga = min(rng.sample(ragas, len(ragas)), key=lambda r: last_raga[r])
    return key, deity, theme_key, themes[theme_key], raga, (festival or {}).get("festival"), weekday


def pick_thumb_line(history, instrument: str, seed: int) -> str:
    """A thumbnail hook from themes.json's _thumbnail_lines, not one of the last 5 used."""
    instr = instrument.split(" & ")[0].replace("Temple Instrumental", "Music").upper()
    lines = [t.replace("{instr}", instr) for t in load("themes.json")["_thumbnail_lines"]]
    lines = [t for t in lines if len(t) <= 22]
    used = [v.get("thumb") for v in history["videos"][-5:]]
    fresh = [t for t in lines if t not in used] or lines
    return random.Random(seed).choice(fresh)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="YYYY-MM-DD (default: today in India)")
    ap.add_argument("--deity")
    ap.add_argument("--theme")
    ap.add_argument("--minutes", type=float)
    ap.add_argument("--music", choices=["auto", "lyria", "synth"])
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--test", action="store_true", help="short and quick: 3 min video, 4 images")
    args = ap.parse_args()

    settings = load("settings.json")
    if args.music:
        os.environ["MUSIC_SOURCE"] = args.music
    minutes = args.minutes or float(os.getenv("MINUTES") or 0) or settings["video_minutes"]
    n_images = settings["images_per_video"]
    if args.test:
        minutes, n_images = args.minutes or 3, 4
        settings.setdefault("shorts", {})["seconds"] = 20

    day = date.fromisoformat(args.date) if args.date else datetime.now(IST).date()
    history = load_history()
    key, deity, theme_key, theme, raga, festival, weekday = choose(day, history, settings, args)
    seed = int(day.strftime("%Y%m%d"))
    log(f"== {day} ({weekday}) | {deity['name']} | {theme['label']} | raga {raga}"
        + (f" | festival: {festival}" if festival else "") + f" | {minutes:.0f} min ==")

    if settings.get("upload", {}).get("enabled", True) and not args.no_upload:
        youtube_upload.check_login(log, minutes)

    # 1. images (first, because it's quick and the run should stop early if there aren't enough).
    # If today's god doesn't have enough good images, a backup god from deities.json is used instead.
    will_upload = settings.get("upload", {}).get("enabled", True) and not args.no_upload
    need = max(4, math.ceil(minutes / settings.get("max_minutes_per_image", 7.5)))  # each image shown once
    used_urls = {u for v in recent(history, day, 45) for u in v.get("images", [])}
    gods = load("deities.json")
    tries = [key] if args.deity else list(dict.fromkeys(
        [key] + gods["weekdays"][weekday] + gods.get("backup", {}).get(weekday, []) + gods.get("backup", {}).get("any", [])))
    problem = ""
    for attempt, try_key in enumerate(tries):
        if attempt:
            log(f"  -> trying a backup god instead: {try_key}")
            key, deity, theme_key, theme, raga, festival, weekday = choose(
                day, history, settings, argparse.Namespace(**{**vars(args), "deity": try_key}))
            log(f"== {day} ({weekday}) | {deity['name']} | {theme['label']} | raga {raga} | {minutes:.0f} min ==")
        work = OUT / f"{day}_{key}"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        tmp = work / "work"
        tmp.mkdir()
        log("1/5 Images")
        pics, checked = image_mod.gather(deity, n_images, tmp / "img", used_urls, seed, log)
        if will_upload and not checked:
            problem = ("Gemini couldn't check the images (see above), so nothing is uploaded today - "
                       "unchecked images can be unrelated or disrespectful, which hurts the channel.")
        elif len(pics) < min(need, n_images):
            problem = (f"Only {len(pics)} good images for {deity['name']} (need {need} so no picture repeats). "
                       f"Add more search words for '{key}' in deities.json.")
        else:
            problem = ""
            break
        log(f"  ! {problem}")
        shutil.rmtree(work, ignore_errors=True)
    if problem:
        raise SystemExit(f"No god had enough good images today - not uploading a low-quality video. Last problem: {problem}")
    paths = [p["path"] for p in pics]

    # mantra chant FIRST (takes seconds): if it is wanted but can't be made, stop now - not after an hour
    log("2/5 Mantra chant + music")
    ch = settings.get("chant", {})
    takes = []
    if ch.get("in_long", True) or ch.get("in_short", True):
        takes = voice.chants(deity["mantra_te"], deity["mantra"], deity["name"], tmp / "chant",
                             ch.get("voice", "te-IN-MohanNeural"), ch.get("takes", 3), log,
                             ch.get("engine", "edge"))
        if not takes and ch.get("required", True):
            raise SystemExit("The mantra chant voice could not be made (see the lines above), so nothing is "
                             "uploaded today - a video without the chant is not what this channel posts. "
                             "To post music-only on such days, set \"required\": false under \"chant\" in settings.json.")

    # the long video's pictures are rendered in the background while the music records (saves ~1 hour)
    pool = ThreadPoolExecutor(max_workers=1)
    visuals_job = pool.submit(video.long_visuals, paths, settings, theme["label"], deity["mantra"], minutes,
                              tmp, seed, log)

    # music - as long as the video, so nothing in it repeats
    wav, source = music_mod.make_music(tmp / "music.wav", minutes * 60, theme, deity, raga, settings, seed, log)
    if duration(wav) < minutes * 60 - 5:  # never loop music to fill the time
        log(f"  ! music is only {duration(wav) / 60:.1f} min - making the full length with the synth instead")
        os.environ["MUSIC_SOURCE"] = "synth"
        wav, source = music_mod.make_music(tmp / "music.wav", minutes * 60, theme, deity, raga, settings, seed, log)
    log(f"  music ready ({source}, {duration(wav) / 60:.1f} min, all unique)")

    # 3. videos
    log("3/5 Video")
    long_voice = None
    if takes and ch.get("in_long", True):
        long_voice = video.chant_track(takes, minutes * 60, tmp / "long_voice.wav", seed,
                                       every=ch.get("long_every_minutes", 3) * 60, reps=ch.get("long_repeats", 4))
    visuals = visuals_job.result()
    pool.shutdown()
    long_mp4 = video.finish_long(visuals, wav, minutes, tmp, work / "video.mp4", log, long_voice)
    got = duration(long_mp4)
    if abs(got - minutes * 60) > 10:
        raise SystemExit(f"Video came out {got:.0f}s instead of {minutes * 60:.0f}s - not uploading.")
    short_mp4 = None
    if settings.get("shorts", {}).get("enabled", True):
        (work / "short").mkdir()
        short_mp4 = video.build_short(paths, wav, settings, deity["mantra"], minutes, tmp,
                                      work / "short" / "video.mp4", seed, log,
                                      takes if ch.get("in_short", True) else None)

    # 4. words + thumbnail
    log("4/5 Title, description, thumbnail")
    info = {"deity_name": deity["name"], "deity_te": deity["telugu"], "mantra": deity["mantra"],
            "mantra_te": deity["mantra_te"], "festival": festival, "weekday": weekday, "date": day.isoformat(),
            "minutes": minutes, "theme_label": theme["label"], "raga": raga, "mood": deity["mood"],
            "chant": bool(long_voice), "chant_every": ch.get("long_every_minutes", 3),
            "chant_reps": ch.get("long_repeats", 4)}
    meta = writer.write(info, log)
    credits = [p["credit"] for p in pics if p["source"] == "wikimedia"]
    if any(p["source"] == "pixabay" for p in pics):
        credits.append("Some images from Pixabay (pixabay.com), free for commercial use")
    hashtags = writer.hashtags(meta, info, settings.get("channel_hashtags", []))
    log(f"  hashtags: {' '.join(hashtags)}")
    description = meta.description + "\n" + writer.footer(info, source, credits, hashtags,
                                                          settings.get("channel_name", ""))
    tag = f"{festival} special" if festival else f"{weekday} special"
    length = f"{minutes / 60:g} HOUR" if minutes >= 60 else f"{minutes:.0f} MIN"
    thumb_line = pick_thumb_line(history, theme["label"], seed)
    thumb = video.thumbnail(paths[0], deity["mantra"], f"{thumb_line} - {length}", tag, work / "thumbnail.jpg")
    (work / "upload.txt").write_text(f"{meta.title}\n\n{description}\n\nTags: {', '.join(meta.tags)}\n",
                                     encoding="utf-8")
    (work / "plan.json").write_text(json.dumps({**info, "theme": theme_key, "music_source": source,
                                                "images": [p["url"] for p in pics]}, ensure_ascii=False, indent=2),
                                    encoding="utf-8")

    # 5. upload
    upload_on = settings.get("upload", {}).get("enabled", True) and not args.no_upload
    if not upload_on:
        log(f"5/5 Upload skipped. Files are in {work}")
        return
    log("5/5 Upload")
    publish_at = youtube_upload.publish_time(settings)
    vid = youtube_upload.upload(long_mp4, thumb, meta.title, description, meta.tags, settings, log, publish_at)
    url = f"https://youtu.be/{vid}"
    (work / "youtube_url.txt").write_text(url, encoding="utf-8")
    if settings["upload"].get("playlists", True):
        youtube_upload.add_to_playlist(
            vid, f"{deity['name']} Devotional Instrumental | {deity['telugu']}"[:150],
            f"Peaceful instrumental devotional music for {deity['name']} ({deity['mantra']}). New videos every week.",
            history.setdefault("playlists", {}), log)
    short_url = None
    if short_mp4:
        sdesc = f"{meta.short_description}\n▶ {url}\n"
        if takes and ch.get("in_short", True):
            sdesc += f"\n🎙️ {deity['mantra']} - the mantra chant voice is AI-generated (text-to-speech).\n"
        sdesc += f"\n#shorts {' '.join(hashtags[:8])}"
        sid = youtube_upload.upload(short_mp4, None, meta.short_title, sdesc, meta.tags, settings, log, publish_at)
        short_url = f"https://youtu.be/{sid}"
        (work / "short" / "youtube_url.txt").write_text(short_url, encoding="utf-8")

    history["videos"].append({"date": day.isoformat(), "deity": key, "theme": theme_key, "raga": raga,
                              "music": source, "thumb": thumb_line, "url": url, "short": short_url,
                              "images": [image_mod.ident(p) for p in pics]})
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"Done: {url}" + (f" | Short: {short_url}" if short_url else ""))


if __name__ == "__main__":
    main()
