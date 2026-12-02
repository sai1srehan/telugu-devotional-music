"""Turns images + music into the long video, the vertical Short and the thumbnail.

Long video: every image gets a slow zoom or drift with soft fades. The image segments are rendered
once (about 6 minutes) and repeated under the music, which keeps rendering fast on free GitHub runners.
Tall paintings sit on a blurred copy of themselves instead of black bars.
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from media import duration, ffmpeg

HERE = Path(__file__).parent
TITLE_FONT = HERE / "assets" / "fonts" / "CinzelDecorative-Bold.ttf"
BOLD_FONT = HERE / "assets" / "fonts" / "Anton-Regular.ttf"
GOLD, WHITE, BLACK, SAFFRON = (255, 205, 80), (255, 255, 255), (0, 0, 0), (235, 110, 20)
ZOOM_MARGIN = 1.5  # frames are made 1.5x bigger than the video so the zoom stays smooth


def compose(src: Path, size: tuple[int, int]) -> Image.Image:
    """Image on a blurred, darkened copy of itself (or full-frame if its shape already fits)."""
    W, H = size
    im = Image.open(src).convert("RGB")
    if abs(im.width / im.height - W / H) < 0.18:
        frame = ImageOps.fit(im, (W, H), Image.LANCZOS)
    else:
        bg = ImageOps.fit(im, (W // 4, H // 4), Image.LANCZOS).filter(ImageFilter.GaussianBlur(8))
        frame = ImageEnhance.Brightness(bg.resize((W, H), Image.LANCZOS)).enhance(0.45)
        if H > W and im.width > im.height:  # landscape image in a Short: crop the sides so it fills more
            fg = ImageOps.fit(im, (W, int(H * 0.62)), Image.LANCZOS)
        else:
            fg = ImageOps.contain(im, (int(W * 0.94), int(H * 0.94)), Image.LANCZOS)
        x, y = (W - fg.width) // 2, (H - fg.height) // 2
        shadow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(shadow).rectangle([x + 10, y + 14, x + fg.width + 10, y + fg.height + 14], fill=170)
        frame.paste(Image.new("RGB", (W, H), BLACK), (0, 0), shadow.filter(ImageFilter.GaussianBlur(24)))
        frame.paste(fg, (x, y))
    frame = ImageEnhance.Color(frame).enhance(1.12)
    return ImageEnhance.Contrast(frame).enhance(1.05)


def _fit(text, font_file, max_w, max_h, start=300):
    size = start
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    while size > 12:
        f = ImageFont.truetype(str(font_file), size)
        l, t, r, b = probe.textbbox((0, 0), text, font=f, stroke_width=max(2, size // 14))
        if r - l <= max_w and b - t <= max_h:
            return f
        size = int(size * 0.94)
    return ImageFont.truetype(str(font_file), 12)


def _draw(img: Image.Image, center_x, y, text, font, fill, stroke=None):
    """Centred text with outline + soft glow. Returns bottom y."""
    sw = stroke if stroke is not None else max(2, font.size // 14)
    d = ImageDraw.Draw(img)
    l, t, r, b = d.textbbox((0, 0), text, font=font, stroke_width=sw)
    x = center_x - (r - l) // 2 - l
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).text((x, y), text, font=font, fill=(0, 0, 0, 220), stroke_width=sw * 3,
                              stroke_fill=(0, 0, 0, 220))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(max(4, font.size // 8))))
    ImageDraw.Draw(img).text((x, y), text, font=font, fill=fill, stroke_width=sw, stroke_fill=BLACK)
    return y + (b - t)


def overlay(size, mantra: str, subtitle: str, out: Path, vertical=False) -> Path:
    """Transparent PNG: mantra in gold + a small subtitle, near the bottom (or top for Shorts)."""
    W, H = size
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    mf = _fit(mantra.upper(), TITLE_FONT, int(W * 0.8), int(H * (0.055 if vertical else 0.075)))
    sf = _fit(subtitle.upper(), TITLE_FONT, int(W * 0.7), int(H * (0.028 if vertical else 0.04)))
    y = int(H * (0.08 if vertical else 0.80))
    y = _draw(img, W // 2, y, mantra.upper(), mf, GOLD) + int(H * 0.012)
    _draw(img, W // 2, y, subtitle.upper(), sf, WHITE)
    img.save(out)
    return out


def _segment(frame_jpg: Path, size, seconds, fps, style, overlay_png: Path | None, out: Path):
    W, H = size
    n = max(1, int(round(seconds * fps)))
    zin, zout = f"1+0.10*on/{n}", f"1.10-0.10*on/{n}"
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    moves = {
        "in": (zin, cx, cy),
        "out": (zout, cx, cy),
        "left": ("1.08", f"(iw-iw/zoom)*(1-on/{n})", cy),
        "right": ("1.08", f"(iw-iw/zoom)*on/{n}", cy),
    }
    z, x, y = moves[style]
    fade = min(1.5, seconds / 4)
    vf = (f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps},setsar=1,"
          f"fade=t=in:st=0:d={fade},fade=t=out:st={seconds - fade:.2f}:d={fade}")
    args = ["-loop", "1", "-framerate", fps, "-t", seconds, "-i", frame_jpg]
    if overlay_png:
        args += ["-i", overlay_png, "-filter_complex", f"[0:v]{vf}[v];[v][1:v]overlay=0:0,format=yuv420p[o]",
                 "-map", "[o]"]
    else:
        args += ["-vf", f"{vf},format=yuv420p"]
    ffmpeg(args + ["-frames:v", n, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-maxrate", "6M", "-bufsize", "12M",
                   "-g", fps * 4, out], timeout=1200)


def render_visuals(images: list[Path], size, seconds_each, fps, overlay_png, work: Path, tag: str,
                   seed: int, log=print, workers: int = 1) -> Path:
    rng = random.Random(seed)
    W, H = size
    big = (int(W * ZOOM_MARGIN) // 2 * 2, int(H * ZOOM_MARGIN) // 2 * 2)
    from concurrent.futures import ThreadPoolExecutor

    styles = ["in", "out", "left", "right"]
    jobs = []
    for i, src in enumerate(images):
        frame = work / f"{tag}_frame{i:02d}.jpg"
        compose(src, big).save(frame, "JPEG", quality=92)
        style = styles[i % 4] if i % 2 == 0 else rng.choice(styles)
        jobs.append((frame, style, work / f"{tag}_seg{i:02d}.mp4"))
    done = [0]

    def run(job):
        frame, style, out = job
        _segment(frame, size, seconds_each, fps, style, overlay_png, out)
        done[0] += 1
        log(f"    {tag}: image {done[0]}/{len(images)} rendered")
        return out

    with ThreadPoolExecutor(max_workers=workers) as pool:
        parts = list(pool.map(run, jobs))
    lst = work / f"{tag}_list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    joined = work / f"{tag}_visuals.mp4"
    ffmpeg(["-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", joined.name], cwd=work)
    return joined


CHANT_RATE = 48000


def chant_track(takes: list[Path], total: float, out: Path, seed: int, first: float = 20.0,
                every: float = 180.0, reps: int = 4, end_margin: float = 12.0) -> Path | None:
    """One full-length voice track: blocks of `reps` chants, a block roughly every `every` seconds
    (every=0: one block only). To avoid an obviously repeated loop, each chant picks one of the different
    recorded takes (never the same take twice in a row), and the pauses, block times and loudness vary."""
    import wave

    import numpy as np

    clips, rate = [], None
    for p in takes:
        with wave.open(str(p), "rb") as w:
            rate = rate or w.getframerate()
            if w.getframerate() != rate or w.getnchannels() != 1:
                continue
            clips.append(np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32))
    if not clips:
        return None
    rng = random.Random(seed)
    track = np.zeros(int(total * rate), np.float32)
    stop = total - end_margin
    t, last, placed = first, -1, 0
    while t < stop:
        pos = t
        for _ in range(reps):
            choices = [i for i in range(len(clips)) if i != last] or [0]
            last = rng.choice(choices)
            clip = clips[last] * rng.uniform(0.88, 1.0)
            if pos + len(clip) / rate > stop:
                break
            s = int(pos * rate)
            track[s:s + len(clip)] += clip
            placed += 1
            pos += len(clip) / rate + rng.uniform(2.4, 3.8)
        if not every:
            break
        t += every + rng.uniform(-25, 25)
    if not placed:
        return None
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.clip(track, -32768, 32767).astype(np.int16).tobytes())
    return out


def _with_chant(music: str, voice: str, out_label: str) -> str:
    """Mixes the voice track over the music with a temple echo; the music dips only while the mantra is chanted."""
    return (f"{voice}aresample={CHANT_RATE},aformat=channel_layouts=stereo,"
            f"aecho=0.8:0.55:90|180:0.28|0.15,volume=1.5,asplit[v1][v2];"
            f"{music}aresample={CHANT_RATE},aformat=channel_layouts=stereo[mu];"
            f"[mu][v1]sidechaincompress=threshold=0.03:ratio=5:attack=40:release=900[md];"
            f"[md][v2]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95{out_label}")


def long_audio(music: Path, total: float, out: Path, xfade=8.0, voice_track: Path | None = None) -> Path:
    """The soundtrack: the music (made as long as the video, so nothing repeats) + the chant track.
    Only if the music is shorter than the video (should not happen) is it extended with crossfades."""
    unique = duration(music)
    copies = 1
    if total - unique <= 15:  # a few seconds short: pad with silence under the fade-out, never loop
        unique = total
    while unique * copies - xfade * (copies - 1) < total:
        copies += 1
    if copies == 1:
        chain, last = f"[0:a]apad=whole_dur={total:.2f}[m]", "[m]"
    else:
        steps, prev = [], "[0:a]"
        for k in range(1, copies):
            steps.append(f"{prev}[{k}:a]acrossfade=d={xfade}:c1=tri:c2=tri[x{k}]")
            prev = f"[x{k}]"
        chain, last = ";".join(steps), prev
    fades = f"afade=t=in:d=3,afade=t=out:st={total - 8:.2f}:d=8"
    if voice_track:
        fc = (f"{chain};{last}atrim=0:{total:.2f}[mt];" + _with_chant("[mt]", f"[{copies}:a]", "[mx]")
              + f";[mx]{fades}[a]")
    else:
        fc = f"{chain};{last}atrim=0:{total:.2f},{fades}[a]"
    args = []
    for _ in range(copies):
        args += ["-i", music]
    if voice_track:
        args += ["-i", voice_track]
    ffmpeg(args + ["-filter_complex", fc, "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", out],
           timeout=2400)
    return out


def mux(visuals: Path, audio: Path, total: float, out: Path) -> Path:
    ffmpeg(["-i", visuals, "-i", audio, "-map", "0:v", "-map", "1:a", "-c", "copy",
            "-t", f"{total:.2f}", "-movflags", "+faststart", out], timeout=2400)
    return out


def short_audio(music: Path, seconds: float, out: Path, takes: list[Path] | None = None, seed: int = 0) -> Path:
    """Music for the Short; with chant `takes`, the mantra is chanted over it (temple echo, music lowered)."""
    start = min(45.0, max(0.0, duration(music) - seconds - 5))
    fades = f"afade=t=in:d=1.5,afade=t=out:st={seconds - 3:.2f}:d=3"
    track = chant_track(takes, seconds, out.with_name("short_voice.wav"), seed, first=2.5, every=0,
                        reps=20, end_margin=4) if takes else None
    if not track:
        ffmpeg(["-ss", start, "-t", seconds, "-i", music, "-af", fades, "-c:a", "aac", "-b:a", "192k", out])
        return out
    graph = _with_chant("[0:a]", "[1:a]", "[mx]") + f";[mx]{fades}[a]"
    ffmpeg(["-ss", start, "-t", seconds, "-i", music, "-i", track, "-filter_complex", graph,
            "-map", "[a]", "-c:a", "aac", "-b:a", "192k", out])
    return out


def thumbnail(src: Path, mantra: str, line2: str, tag: str, out: Path, size=(1280, 720)) -> Path:
    W, H = size
    img = compose(src, size).convert("RGBA")
    # warm glow + darker bottom so the words pop on a phone
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for i in range(H // 2):
        sd.line([(0, H - i), (W, H - i)], fill=int(200 * (1 - i / (H / 2)) ** 1.4))
    img.alpha_composite(Image.merge("RGBA", (*Image.new("RGB", (W, H), BLACK).split(), shade)))

    mf = _fit(mantra.upper(), TITLE_FONT, int(W * 0.92), int(H * 0.16))
    lf = _fit(line2.upper(), BOLD_FONT, int(W * 0.8), int(H * 0.13))
    y = int(H * 0.60)
    y = _draw(img, W // 2, y, mantra.upper(), mf, GOLD, stroke=max(3, mf.size // 10)) + int(H * 0.02)
    _draw(img, W // 2, y, line2.upper(), lf, WHITE, stroke=max(3, lf.size // 12))

    tf = ImageFont.truetype(str(BOLD_FONT), int(H * 0.065))
    d = ImageDraw.Draw(img)
    l, t, r, b = d.textbbox((0, 0), tag.upper(), font=tf)
    px, py, m = int(tf.size * 0.4), int(tf.size * 0.2), int(H * 0.04)
    d.rounded_rectangle([m, m, m + (r - l) + 2 * px, m + (b - t) + 2 * py], radius=tf.size // 3,
                        fill=SAFFRON, outline=WHITE, width=3)
    d.text((m + px - l, m + py - t), tag.upper(), font=tf, fill=WHITE)
    img.convert("RGB").save(out, "JPEG", quality=92, optimize=True)
    if out.stat().st_size > 2_000_000:
        img.convert("RGB").save(out, "JPEG", quality=80, optimize=True)
    return out


def long_visuals(images, settings, theme_label, mantra, minutes, work: Path, seed, log=print) -> Path:
    """Every image is shown ONCE, each for an equal share of the video, so the picture never loops."""
    size = tuple(settings["resolution"])
    total = minutes * 60
    each = total / len(images) + 0.5  # a little extra so the visuals are never shorter than the audio
    ov = overlay(size, mantra, f"{theme_label} Music", work / "overlay.png")
    log(f"  rendering {len(images)} images, {each / 60:.1f} min each (no repeats)")
    return render_visuals(images, size, each, settings.get("fps", 24), ov, work, "long", seed, log, workers=2)


def finish_long(visuals: Path, music: Path, minutes, work: Path, out: Path, log=print,
                voice_track: Path | None = None) -> Path:
    total = minutes * 60
    log(f"  building the {minutes:.0f}-minute soundtrack")
    audio = long_audio(music, total, work / "long_audio.m4a", voice_track=voice_track)
    mux(visuals, audio, total, out)
    return out


def build_short(images, music, settings, mantra, minutes_long, work: Path, out: Path, seed, log=print,
                takes: list[Path] | None = None):
    W, H = settings["resolution"]
    size = (min(W, H), max(W, H))
    seconds = settings.get("shorts", {}).get("seconds", 58)
    picks = images[:3]
    ov = overlay(size, mantra, f"Full {minutes_long:.0f} min video on the channel", work / "overlay_short.png",
                 vertical=True)
    vis = render_visuals(picks, size, seconds / len(picks), settings.get("fps", 24), ov, work, "short", seed, log)
    audio = short_audio(music, seconds, work / "short_audio.m4a", takes, seed)
    mux(vis, audio, seconds, out)
    return out
