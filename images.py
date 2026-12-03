"""Finds free, monetization-safe images of the day's god.

* Wikimedia Commons: only public domain, CC0 and CC BY (share-alike / non-commercial are skipped).
  Raja Ravi Varma's paintings (he died in 1906) are public domain and look great on screen.
* Pixabay: free for commercial use (needs the free PIXABAY_API_KEY).
Images used in the last weeks are avoided so each video looks different.
"""
import hashlib
import json
import os
import random
import re
from pathlib import Path

import requests
from PIL import Image

# Every image Gemini has ever approved, per god (stable page addresses). If Gemini is down on some day,
# only images from this list are used - they were already checked, so the safety rule still holds.
APPROVED = Path(__file__).resolve().parent / "output" / "approved_images.json"


def ident(item: dict) -> str:
    """Stable id of an image: its page (Pixabay download links change every day)."""
    return item.get("page") or item["url"]


def _load_approved() -> dict:
    try:
        return json.loads(APPROVED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _remember_approved(god: str, items: list[dict]):
    data = _load_approved()
    known = data.setdefault(god, [])
    known += [i for i in dict.fromkeys(ident(x) for x in items) if i not in known]
    APPROVED.parent.mkdir(parents=True, exist_ok=True)
    APPROVED.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


UA = {"User-Agent": "telugu-devotional-video-maker/1.0 (automated video tool; python-requests)"}
_GENERIC = {"painting", "raja", "ravi", "varma", "temple", "statue", "idol", "lord", "goddess", "of", "the",
            "photograph", "hindu", "god", "shri", "sri", "murti", "mandir", "samadhi"}
_DEVOTIONAL = ("painting", "idol", "temple", "statue", "murti", "ravi varma", "deity", "god", "lord", "swamy",
               "swami", "goddess", "oleograph", "lithograph", "bronze", "sculpture", "shrine", "puja")
_SKIP = ("map", "logo", "diagram", "stamp", "flag", "coin", "chart", "svg", "poster", "advert", "text",
         "inscription", "manuscript", "page", "book", "cover", "sticker", "tattoo")


def keywords(deity: dict) -> list[str]:
    words = set()
    for q in deity.get("wikimedia", []) + deity.get("pixabay", []):
        words |= {w for w in re.findall(r"[a-z]+", q.lower()) if w not in _GENERIC and len(w) > 2}
    return sorted(words)


def _commercial_ok(lic: str) -> bool:
    lic = lic.strip().lower()
    if lic in ("cc0", "pdm", "public domain") or lic.startswith(("cc0", "public domain", "pd")):
        return True
    return lic.startswith("cc by") and not any(x in lic for x in ("-sa", "-nc", "-nd", " sa", " nc", " nd"))


def search_wikimedia(query: str, kws: list[str]) -> list[dict]:
    r = requests.get("https://commons.wikimedia.org/w/api.php", headers=UA, timeout=30, params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"filetype:bitmap {query}", "gsrlimit": 50,
        "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 2000})
    r.raise_for_status()
    out = []
    for page in (r.json().get("query", {}).get("pages") or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        lic = meta.get("LicenseShortName", {}).get("value", "")
        w, h = info.get("width") or 0, info.get("height") or 0
        if not _commercial_ok(lic) or max(w, h) < 1000 or min(w, h) < 650:
            continue
        title = page["title"].removeprefix("File:").rsplit(".", 1)[0]
        desc = re.sub(r"<[^>]+>", " ", meta.get("ImageDescription", {}).get("value", ""))
        about = f"{title} {desc}".lower()
        if any(x in title.lower() for x in _SKIP) or not any(k in title.lower() for k in kws):
            continue
        artist = re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip() or "Unknown"
        if "might not be" in artist.lower() or "might not be" in about:
            continue  # uploader isn't sure about the copyright: skip
        out.append({"series": re.sub(r"[\d_()\-]+", " ", title.lower()).split(), "url": info.get("thumburl") or info.get("url"), "page": info.get("descriptionurl", ""),
                    "devotional_words": any(w in about for w in _DEVOTIONAL),
                    "credit": f"\"{title}\" by {artist[:80]}, {lic}, via Wikimedia Commons - "
                              f"{info.get('descriptionurl', '')}", "attribution": not lic.lower().startswith(("pd", "public", "cc0")),
                    "source": "wikimedia", "ravi_varma": "ravi varma" in about})
    return out


def search_pixabay(query: str, kws: list[str]) -> list[dict]:
    key = os.getenv("PIXABAY_API_KEY")
    if not key:
        return []
    r = requests.get("https://pixabay.com/api/", headers=UA, timeout=30, params={
        "key": key, "q": query[:100], "image_type": "all", "per_page": 60, "safesearch": "true",
        "min_width": 1200, "order": "popular"})
    r.raise_for_status()
    out = []
    for h in r.json().get("hits", []):
        tags = h.get("tags", "").lower()
        if not any(k in tags for k in kws):
            continue
        out.append({"url": h.get("largeImageURL") or h.get("webformatURL"), "page": h["pageURL"],
                    "credit": f"{h['user']} (Pixabay) - {h['pageURL']}", "attribution": False,
                    "source": "pixabay", "ravi_varma": False, "devotional_words": True})
    return out


def _download(item: dict, dest: Path) -> Path | None:
    name = hashlib.md5(item["url"].encode()).hexdigest()[:12] + ".jpg"
    path = dest / name
    if path.exists():
        return path
    try:
        r = requests.get(item["url"], headers=UA, timeout=60)
        r.raise_for_status()
        tmp = dest / (name + ".part")
        tmp.write_bytes(r.content)
        with Image.open(tmp) as im:
            im = im.convert("RGB")
            if max(im.size) < 1000 or min(im.size) < 600:
                tmp.unlink()
                return None
            im.save(path, "JPEG", quality=93)
        tmp.unlink()
        return path
    except Exception:
        return None


def gather(deity: dict, n: int, dest: Path, recently_used: set[str], seed: int, log=print) -> tuple[list[dict], bool]:
    """Returns (up to n dicts with 'path', 'credit', 'url', 'attribution'; whether Gemini checked them)."""
    dest.mkdir(parents=True, exist_ok=True)
    kws = keywords(deity)
    found, seen = [], set()
    for q in deity.get("wikimedia", []):
        try:
            hits = search_wikimedia(q, kws)
        except Exception as e:
            log(f"    Wikimedia search '{q}' failed: {e}")
            continue
        found += [h for h in hits if h["url"] not in seen and not seen.add(h["url"])]
    for q in deity.get("pixabay", []):
        try:
            hits = search_pixabay(q, kws)
        except Exception as e:
            log(f"    Pixabay search '{q}' failed: {e}")
            continue
        found += [h for h in hits if h["url"] not in seen and not seen.add(h["url"])]
    # at most 2 photos from the same series ("Temple 101", "Temple 102", ...)
    per_series, unique = {}, []
    for h in found:
        key = " ".join(h.get("series", [])) or h["url"]
        per_series[key] = per_series.get(key, 0) + 1
        if per_series[key] <= 2:
            unique.append(h)
    found = unique
    log(f"  {len(found)} usable images found for {deity['name']}")

    rng = random.Random(seed)
    rng.shuffle(found)
    # fresh images first, Ravi Varma paintings first among those
    used = lambda h: ident(h) in recently_used or h["url"] in recently_used  # noqa: E731
    found.sort(key=lambda h: (used(h), not h["ravi_varma"], h["source"] != "wikimedia"))
    candidates = []
    for item in found:
        if len(candidates) >= int(n * 2.5):
            break
        path = _download(item, dest)
        if path:
            candidates.append({**item, "path": path})
    picked, checked = verify(candidates, deity, log)
    if checked:
        _remember_approved(deity["name"], picked)
    else:
        # Gemini is down: fall back to images it approved on earlier days (fresh ones first)
        ok = set(_load_approved().get(deity["name"], []))
        safe = [h for h in found if ident(h) in ok]
        if len(safe) >= 4:
            log(f"  using {len(safe)} images Gemini approved on earlier days (Gemini is unavailable today)")
            picked = []
            for item in safe:
                if len(picked) >= n:
                    break
                path = _download(item, dest)
                if path:
                    picked.append({**item, "path": path})
            checked = len(picked) >= 4
    picked = picked[:n]
    reused = sum(used(p) for p in picked)
    log(f"  downloaded {len(picked)} images ({reused} used in recent videos)")
    return picked, checked


def verify(cands: list[dict], deity: dict, log=print) -> list[dict]:
    """Gemini looks at the images and keeps only respectful, good-looking devotional images of this
    god (drops people who share the name, aircraft called 'Surya', blurry scans, text-heavy posters...).
    Best images come first. If Gemini is unavailable, the keyword-filtered list is used as is."""
    if not cands:
        return cands, False
    if not os.getenv("GEMINI_API_KEY"):
        return [c for c in cands if c.get("devotional_words")], False
    try:
        import io
        from google import genai
        from google.genai import types
        from pydantic import BaseModel

        import gemini_models

        class Verdict(BaseModel):
            good_images_best_first: list[int]
            best_thumbnail: int

        parts = [f"You pick images for a YouTube devotional music video about {deity['name']} "
                 f"({deity['mantra']}). Below are {len(cands)} numbered images. Keep ONLY images that "
                 f"clearly show {deity['name']} (painting, idol, murti, statue, or the god's famous temple) "
                 f"in a respectful way, sharp and pleasant to look at for minutes. Reject: ordinary people, "
                 f"crowds, unrelated objects, other gods as the main subject, blurry/damaged scans, images with "
                 f"lots of text or watermarks, anything disrespectful or scary. Return the numbers of the good "
                 f"images, most beautiful first. Also give best_thumbnail: the ONE good image that works best as a "
                 f"small YouTube thumbnail on a phone - the god's face/figure large and close-up, bright warm "
                 f"colours, high contrast, simple background, no clutter."]
        for i, c in enumerate(cands, 1):
            with Image.open(c["path"]) as im:
                im = im.convert("RGB")
                im.thumbnail((512, 512))
                b = io.BytesIO()
                im.save(b, "JPEG", quality=80)
            parts += [f"Image {i}:", types.Part.from_bytes(data=b.getvalue(), mime_type="image/jpeg")]
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        resp = gemini_models.generate(client, os.getenv("GEMINI_MODEL"), "text", log=log, budget_minutes=25,
                                      contents=parts, config=types.GenerateContentConfig(
                                          response_mime_type="application/json", response_schema=Verdict))
        verdict = Verdict.model_validate_json(resp.text)
        keep = list(dict.fromkeys(i for i in verdict.good_images_best_first if 1 <= i <= len(cands)))
        if verdict.best_thumbnail in keep:  # first image = thumbnail + opening shot
            keep.remove(verdict.best_thumbnail)
            keep.insert(0, verdict.best_thumbnail)
        log(f"  Gemini approved {len(keep)} of {len(cands)} images")
        return [cands[i - 1] for i in keep], True
    except Exception as e:
        log(f"  ! image check by Gemini failed ({type(e).__name__}: {str(e)[:150]}) - keeping only images "
            "whose description says painting / idol / temple etc.")
        return [c for c in cands if c.get("devotional_words")], False
