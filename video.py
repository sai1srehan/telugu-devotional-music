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
                   seed: int, log=print) -> Path:
    rng = random.Random(seed)
    W, H = size
    big = (int(W * ZOOM_MARGIN) // 2 * 2, int(H * ZOOM_MARGIN) // 2 * 2)
    parts = []
    styles = ["in", "out", "left", "right"]
    for i, src in enumerate(images):
        frame = work / f"{tag}_frame{i:02d}.jpg"
        compose(src, big).save(frame, "JPEG", quality=92)
        out = work / f"{tag}_seg{i:02d}.mp4"
        style = styles[i % 4] if i % 2 == 0 else rng.choice(styles)
        _segment(frame, size, seconds_each, fps, style, overlay_png, out)
        parts.append(out)
        log(f"    {tag}: image {i + 1}/{len(images)} rendered")
    lst = work / f"{tag}_list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    joined = work / f"{tag}_visuals.mp4"
    ffmpeg(["-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", joined.name], cwd=work)
    return joined


CHANT_RATE, CHANT_GAP = 48000, 3.0


def _chant_track(src: str, length: float, reps: int, every: float, total: float, first: float) -> str:
    """ffmpeg filter: `reps` chants with pauses, that block repeated every `every` s (0 = once), temple echo."""
    step = length + CHANT_GAP
    f = (f"{src}aresample={CHANT_RATE},aformat=channel_layouts=stereo,apad=pad_dur={CHANT_GAP},"
         f"aloop=loop=-1:size={int(step * CHANT_RATE)},atrim=0:{reps * step - CHANT_GAP:.3f}")
    if every:
        f += f",apad=whole_dur={every:.3f},aloop=loop=-1:size={int(every * CHANT_RATE)}"
    # apad at the end: the chant track must last the whole video, or the mix stops at the last chant
    return f + (f",atrim=0:{total:.3f},adelay={int(first * 1000)}:all=1,"
                f"aecho=0.8:0.55:90|180:0.28|0.15,volume=1.5,apad=whole_dur={total + first:.3f}")


def _with_chant(music: str, chant_filter: str, out_label: str) -> str:
    """Mixes the chant over the music; the music dips only while the mantra is being chanted."""
    return (f"{chant_filter},asplit[v1][v2];{music}aresample={CHANT_RATE},aformat=channel_layouts=stereo[mu];"
            f"[mu][v1]sidechaincompress=threshold=0.03:ratio=5:attack=40:release=900[md];"
            f"[md][v2]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95{out_label}")


def long_audio(music: Path, total: float, out: Path, xfade=8.0, chant: Path | None = None,
               chant_every: float = 180, chant_reps: int = 4) -> Path:
    """Repeats the music with smooth crossfades until it fills the video (+ the mantra chant now and then)."""
    unique = duration(music)
    copies = 1
    while unique * copies - xfade * (copies - 1) < total:
        copies += 1
    if copies == 1:
        chain, last = "[0:a]anull[m]", "[m]"
    else:
        steps, prev = [], "[0:a]"
        for k in range(1, copies):
            steps.append(f"{prev}[{k}:a]acrossfade=d={xfade}:c1=tri:c2=tri[x{k}]")
            prev = f"[x{k}]"
        chain, last = ";".join(steps), prev
    fades = f"afade=t=in:d=3,afade=t=out:st={total - 8:.2f}:d=8"
    if chant:
        ct = _chant_track(f"[{copies}:a]", duration(chant), chant_reps, chant_every, total - 12, 20.0)
        fc = f"{chain};{last}atrim=0:{total:.2f}[mt];" + _with_chant("[mt]", ct, "[mx]") + f";[mx]{fades}[a]"
    else:
        fc = f"{chain};{last}atrim=0:{total:.2f},{fades}[a]"
    args = []
    for _ in range(copies):
        args += ["-i", music]
    if chant:
        args += ["-i", chant]
    ffmpeg(args + ["-filter_complex", fc, "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", out],
           timeout=2400)
    return out


def mux(visuals: Path, audio: Path, total: float, out: Path) -> Path:
    ffmpeg(["-stream_loop", "-1", "-i", visuals, "-i", audio, "-map", "0:v", "-map", "1:a", "-c", "copy",
            "-t", f"{total:.2f}", "-movflags", "+faststart", out], timeout=2400)
    return out


def short_audio(music: Path, seconds: float, out: Path, chant: Path | None = None) -> Path:
    """Music for the Short; with `chant`, the mantra is repeated over it (temple echo, music lowered)."""
    start = min(45.0, max(0.0, duration(music) - seconds - 5))
    fades = f"afade=t=in:d=1.5,afade=t=out:st={seconds - 3:.2f}:d=3"
    if not chant:
        ffmpeg(["-ss", start, "-t", seconds, "-i", music, "-af", fades, "-c:a", "aac", "-b:a", "192k", out])
        return out
    length = duration(chant)
    reps = max(1, int((seconds - 4 - 2.5 + CHANT_GAP) // (length + CHANT_GAP)))  # whole chants, before fade-out
    graph = _with_chant("[0:a]", _chant_track("[1:a]", length, reps, 0, seconds, 2.5), "[mx]") + f";[mx]{fades}[a]"
    ffmpeg(["-ss", start, "-t", seconds, "-i", music, "-i", chant, "-filter_complex", graph,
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


def build_long(images, music, settings, theme_label, mantra, minutes, work: Path, out: Path, seed, log=print,
               chant: Path | None = None):
    size = tuple(settings["resolution"])
    fps = settings.get("fps", 24)
    total = minutes * 60
    ov = overlay(size, mantra, f"{theme_label} Music", work / "overlay.png")
    log(f"  rendering {len(images)} image segments")
    vis = render_visuals(images, size, settings.get("seconds_per_image", 30), fps, ov, work, "long", seed, log)
    log(f"  building the {minutes:.0f}-minute soundtrack")
    ch = settings.get("chant", {})
    audio = long_audio(music, total, work / "long_audio.m4a", chant=chant,
                       chant_every=ch.get("long_every_minutes", 3) * 60, chant_reps=ch.get("long_repeats", 4))
    mux(vis, audio, total, out)
    return out


def build_short(images, music, settings, mantra, minutes_long, work: Path, out: Path, seed, log=print,
                chant: Path | None = None):
    W, H = settings["resolution"]
    size = (min(W, H), max(W, H))
    seconds = settings.get("shorts", {}).get("seconds", 58)
    picks = images[:3]
    ov = overlay(size, mantra, f"Full {minutes_long:.0f} min video on the channel", work / "overlay_short.png",
                 vertical=True)
    vis = render_visuals(picks, size, seconds / len(picks), settings.get("fps", 24), ov, work, "short", seed, log)
    audio = short_audio(music, seconds, work / "short_audio.m4a", chant)
    mux(vis, audio, seconds, out)
    return out
