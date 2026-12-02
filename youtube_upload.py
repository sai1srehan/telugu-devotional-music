"""Uploads videos to YouTube (YouTube Data API v3, free quota of 10,000 units/day = ~5 uploads).

One-time setup (see README):
  1. Save your OAuth "Desktop app" client file here as client_secret.json
  2. python youtube_upload.py --login     (pick the DEVOTIONAL channel in the browser)
  3. Paste the whole content of token.json into the GitHub secret YOUTUBE_TOKEN_JSON

Monetization-related settings sent with every upload:
  * containsSyntheticMedia = true  (YouTube's "altered or synthetic content" label - required for AI music)
  * madeForKids = false            (kids videos get no personalised ads, so much lower earnings)
  * category Music, language Telugu, added to a playlist per god (playlists = more watch time)
"""
import base64
import binascii
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLIENT = ROOT / "client_secret.json"
TOKEN = ROOT / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube"]  # upload + playlists


def _client_file() -> Path | None:
    """client_secret.json, or the file as Google names it (client_secret_1234-abc.apps.googleusercontent.com.json)."""
    if CLIENT.exists():
        return CLIENT
    found = sorted(ROOT.glob("client_secret*.json"))
    return found[0] if found else None


def login():
    from google_auth_oauthlib.flow import InstalledAppFlow
    client = _client_file()
    if not client:
        sys.exit(f"Download your OAuth client (Desktop app) from Google Cloud and save it as {CLIENT}")
    flow = InstalledAppFlow.from_client_secrets_file(str(client), SCOPES)
    # offline + consent so Google always returns a refresh_token (needed on GitHub, where nobody can log in)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    print(f"Saved {TOKEN}\nFor GitHub: paste the whole content of token.json into the secret YOUTUBE_TOKEN_JSON")


def _parse_token(raw: str) -> dict:
    """token.json content -> dict. Forgives common copy-paste slips (BOM, quotes/backticks, base64).
    Never prints the secret itself."""
    text = raw.strip().lstrip("﻿").strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"`":
        text = text[1:-1].strip()
    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        try:
            data = json.loads(base64.b64decode(text, validate=False).decode("utf-8-sig"))
        except (binascii.Error, ValueError):
            pass
    fix = ("Run  python youtube_upload.py --login  on your PC, open the token.json it creates, and paste ALL "
           "of it (starting with { and ending with }) into the GitHub secret YOUTUBE_TOKEN_JSON.")
    if not isinstance(data, dict):
        raise RuntimeError(f"The YouTube token is not valid JSON ({len(raw)} characters, starts with "
                           f"{text[:1]!r}). {fix}")
    if "installed" in data or "web" in data:
        raise RuntimeError(f"YOUTUBE_TOKEN_JSON holds the client_secret file, not the login token. {fix}")
    missing = [k for k in ("refresh_token", "client_id", "client_secret") if not data.get(k)]
    if missing:
        raise RuntimeError(f"The YouTube token is missing {', '.join(missing)}. {fix}")
    return data


def check_login(log=print, minutes: float = 0):
    """Called at the start of a run, so a bad token stops it in seconds instead of after an hour of work."""
    items = _service().channels().list(part="snippet,status", mine=True).execute().get("items", [])
    if not items:
        raise RuntimeError(
            "The YouTube login works, but that Google account has no YouTube channel (youtubeSignupRequired). "
            "Create the channel on youtube.com with that account (or, for a brand channel, pick the channel "
            "name on the 'Choose an account' screen), then run  python youtube_upload.py --login  again and "
            "paste the new token.json into the GitHub secret YOUTUBE_TOKEN_JSON.")
    log(f"  YouTube login OK - uploading to channel: {items[0]['snippet']['title']}")
    long_ok = (items[0].get("status") or {}).get("longUploadsStatus")
    if minutes > 15 and long_ok != "allowed":
        raise RuntimeError(
            f"YouTube only accepts videos over 15 minutes from verified channels (this channel: {long_ok}), "
            f"and today's video is {minutes:.0f} min. Verify the channel with your phone number at "
            "https://www.youtube.com/verify (signed in as the channel's account), then run again.")


def _service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    raw = os.getenv("YOUTUBE_TOKEN_JSON") or (TOKEN.read_text(encoding="utf-8") if TOKEN.exists() else "")
    if not raw.strip():
        raise RuntimeError("Not logged in to YouTube: run  python youtube_upload.py --login  "
                           "(or set the YOUTUBE_TOKEN_JSON secret on GitHub)")
    creds = Credentials.from_authorized_user_info(_parse_token(raw), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _clean(text, limit):
    return text.replace("<", "").replace(">", "")[:limit]  # YouTube rejects < and >


def _fit_tags(tags, limit=480):
    out, used = [], 0
    for t in dict.fromkeys(_clean(t, 100).strip() for t in tags):
        cost = len(t) + (2 if " " in t else 0) + 1
        if t and used + cost <= limit:
            out.append(t)
            used += cost
    return out


def publish_time(settings: dict, now=None):
    """Next 'publish_time_ist' (e.g. "06:00") as a UTC datetime, or None to publish right away
    (not set, or already passed / less than 10 minutes away today)."""
    from datetime import datetime, timedelta, timezone
    hhmm = settings.get("upload", {}).get("publish_time_ist")
    if not hhmm:
        return None
    ist = timezone(timedelta(hours=5, minutes=30))
    now = now or datetime.now(timezone.utc)
    h, m = map(int, hhmm.split(":"))
    at = now.astimezone(ist).replace(hour=h, minute=m, second=0, microsecond=0)
    return at.astimezone(timezone.utc) if at - now >= timedelta(minutes=10) else None


def upload(video: Path, thumbnail: Path | None, title: str, description: str, tags: list[str],
           settings: dict, log=print, publish_at=None) -> str:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    up = settings.get("upload", {})
    yt = _service()
    snippet = {"title": _clean(title, 100), "description": _clean(description, 5000),
               "tags": _fit_tags(tags), "categoryId": str(up.get("category_id", "10")),
               "defaultLanguage": "te", "defaultAudioLanguage": "te"}
    status = {"privacyStatus": up.get("privacy", "public"), "selfDeclaredMadeForKids": False,
              "embeddable": True, "license": "youtube"}
    if up.get("ai_disclosure", True):
        status["containsSyntheticMedia"] = True
    if publish_at and status["privacyStatus"] == "public":
        # YouTube's scheduled release: private now, public by itself at publishAt
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        log(f"  scheduled to go public at {publish_at.strftime('%H:%M')} UTC "
            f"({up.get('publish_time_ist')} India time)")
    body = {"snippet": snippet, "status": status}
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=16 * 1024 * 1024, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response, last = None, -10
    while response is None:
        st, response = request.next_chunk()
        if st and st.progress() * 100 >= last + 10:
            last = int(st.progress() * 100)
            log(f"  uploading... {last}%")
    vid = response["id"]
    got = (response.get("status") or {}).get("privacyStatus", status["privacyStatus"])
    log(f"  uploaded: https://youtu.be/{vid} ({got})")
    if got != status["privacyStatus"]:
        log(f"  ! YouTube made this video {got.upper()} although we asked for {status['privacyStatus']}. "
            "Uploads from a Google Cloud project that hasn't passed YouTube's free API audit are locked "
            "private. Switch it to Public in YouTube Studio, and apply here: "
            "https://support.google.com/youtube/contact/yt_api_form")
    if thumbnail and Path(thumbnail).exists():
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumbnail), mimetype="image/jpeg")).execute()
            log("  thumbnail set")
        except HttpError as e:
            log(f"  ! thumbnail not set - verify your channel at https://www.youtube.com/verify ({e.status_code})")
    return vid


def add_to_playlist(video_id: str, title: str, description: str, cache: dict, log=print) -> str | None:
    """Adds the video to the playlist called `title`, creating it the first time. cache: {title: id}."""
    try:
        yt = _service()
        pid = cache.get(title)
        if not pid:
            page = None
            while not pid:
                res = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=page).execute()
                pid = next((p["id"] for p in res.get("items", []) if p["snippet"]["title"] == title), None)
                page = res.get("nextPageToken")
                if not page:
                    break
        if not pid:
            pid = yt.playlists().insert(part="snippet,status", body={
                "snippet": {"title": _clean(title, 150), "description": _clean(description, 5000),
                            "defaultLanguage": "te"},
                "status": {"privacyStatus": "public"}}).execute()["id"]
            log(f"  created playlist '{title}'")
        yt.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute()
        cache[title] = pid
        log(f"  added to playlist '{title}'")
        return pid
    except Exception as e:
        log(f"  ! playlist step failed ({type(e).__name__}: {str(e)[:150]}) - the video itself is fine")
        return None


if __name__ == "__main__":
    if "--login" in sys.argv:
        login()
    else:
        print(__doc__)
