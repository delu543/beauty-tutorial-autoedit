"""Stream real source frames, compose at 4K, remux once, preserve one AAC track."""

import math
import subprocess as sp

import cv2
import numpy as np
from PIL import Image

from .art import Layers, smooth
from .boards import board
from .codec import TAG, choose, options
from .paths import cmd, dump, require


def grade(spec):
    x = np.arange(256) / 255.0
    base = x ** spec.get("gamma", 1) * 255
    return np.stack(
        [
            np.rint(np.clip(base + off * np.sin(x * math.pi), 0, 255))
            for off in spec.get("balance", [0, 0, 0])
        ],
        axis=1,
    ).astype("uint8")[None, :, :]


def source_frames(p, m, first=0, count=None, divisor=1):
    W, H = [i // divisor for i in p.canvas.size]
    FPS = p.canvas.fps
    count = count if count is not None else m["frames"]
    rate = FPS * m.get("speed", 1)
    seek = m["start"] + first / rate
    key = m["src"]
    track = next(t for t in p._probes[key]["streams"] if t["codec_type"] == "video")
    # Normalize frame cadence, then select the editorial crop before resizing.
    mat = "bt709" if key in p.conversions else track.get("color_space")
    matrix = ":in_color_matrix=" + mat if mat in ("bt709", "bt470bg", "smpte170m") else ""
    zoom = m.get("zoom", 1)
    fx, fy = m.get("focus", [0.5, 0.5])
    ratio = W / H
    crop = f"crop=w='min(iw,ih*{ratio})/{zoom}':h='min(ih,iw/{ratio})/{zoom}':x='clip(iw*{fx}-ow/2,0,iw-ow)':y='clip(ih*{fy}-oh/2,0,ih-oh)'"
    vf = (
        f"fps=fps={rate}:start_time=0:eof_action=pass,"
        + crop
        + f",scale={W}:{H}:flags=bicubic+accurate_rnd:out_range=pc"
        + matrix
        + ",setsar=1,format=rgb24"
    )
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-threads",
        "3",
        "-protocol_whitelist",
        "file,pipe",
        "-ss",
        str(seek),
        "-i",
        str(p.video(key)),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-filter_threads",
        "3",
        "-vf",
        vf,
        "-frames:v",
        str(count),
        "-f",
        "rawvideo",
        "-",
    ]
    lut = grade(m.get("grade", {}))
    with sp.Popen(args, stdout=sp.PIPE, bufsize=2**20) as proc:
        try:
            for i in range(count):
                b = proc.stdout.read(W * H * 3)
                require(len(b) == W * H * 3, f"Decode ended early at shot {m['at']}, frame {i}")
                yield cv2.LUT(np.frombuffer(b, "uint8").reshape(H, W, 3), lut)
            require(proc.wait() == 0, "Source decode failure")
        finally:
            if proc.poll() is None:
                proc.terminate()


def reframe(a, m, u):
    z = m.get("push", 0)
    if not z:
        return a
    u = 0.57 * u + 0.43 * smooth(u)
    scale = 1 + abs(z) * (u if z > 0 else 1 - u)
    h, w = a.shape[:2]
    x, y = m.get("focus", [0.5, 0.5])
    mat = cv2.getRotationMatrix2D((w * x, h * y), 0, scale)
    return cv2.warpAffine(a, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def preflight(p, run):
    W, H = p.canvas.size
    layers = Layers(p)
    dump(run / "qc/layers.json", layers.rects)
    report = []
    used = set(m["board"] for m in p.shots if "board" in m)
    for key in sorted(used):
        view = board(p, key, report)
        for t in (0, 0.5, 1):
            rgb = view(t)
            require(rgb.shape == (H, W, 3), "Wrong board size")
            f = Image.fromarray(rgb)
            f.thumbnail(p.canvas.at(1280))
            f.save(
                run / "qc" / f"plate-{sorted(used).index(key):02d}-{int(100 * t)}.jpg", quality=95
            )
    dump(run / "qc/alignment.json", report)
    # Board-only HDR stills are discovered during preflight, after timeline compilation.
    dump(run / "qc/color.json", p.conversions)
    return layers


def shot_frames(p, m, first, count, divisor):
    import itertools

    total = m["frames"]
    if "board" in m:
        make = board(p, m["board"], [])

        def photo(j):
            rgb = make(j / max(1, total - 1))
            if divisor != 1:
                rgb = cv2.resize(rgb, p.canvas.at(3840 // divisor), interpolation=cv2.INTER_AREA)
            return rgb

        if m["board"] in p.data["boards"] and p.data["boards"][m["board"]]["kind"] != "compare":
            base = photo(first)
            src = map(np.copy, itertools.repeat(base, count))
        else:
            src = (photo(j) for j in range(first, first + count))
    else:
        src = source_frames(p, m, first, count, divisor)
    for j, rgb in enumerate(src, first):
        yield reframe(rgb, m, j / max(1, total - 1))


def stream(p, run, layers, start=0, stop=None, divisor=1):
    FPS = p.canvas.fps
    stop = p.frames if stop is None else stop
    preview = run is None
    previous = None
    count = 0
    cards = {}
    guides = {}
    if not preview:
        for i, n in enumerate(p.data["cards"], 1):
            cards.setdefault(math.floor(n["at"] * FPS + 1e-6), []).append(i)
        for i, n in enumerate(p.data["chapters"]):
            if n.get("guide"):
                guides.setdefault(int((n["start"] + n["end"]) * FPS / 2), []).append(i)
    hero_end = p.data.get("hero", {}).get("duration", 0.5)
    poster = min(p.frames - 1, round(0.58 * FPS * hero_end))
    for idx, m in enumerate(p.shots):
        offset = round(m["at"] * FPS)
        total = m["frames"]
        first = max(0, start - offset)
        last = min(stop - offset, total)
        if last <= first:
            continue
        fade = round(m.get("dissolve", 0) * FPS)
        if first < fade and previous is None:
            before = p.shots[idx - 1]
            (previous,) = shot_frames(p, before, before["frames"] - 1, 1, divisor)
        for j, image in enumerate(shot_frames(p, m, first, last - first, divisor), first):
            if j < fade:
                k = smooth((j + 1) / (fade + 1))
                image = cv2.addWeighted(previous, 1 - k, image, k, 0)
            if j == total - 1:
                previous = image.copy()
            frame = offset + j
            t = frame / FPS
            if frame in cards:
                clean = layers.apply(image.copy(), t, True)
                for key in cards[frame]:
                    Image.fromarray(clean).save(run / "work" / f"card-{key}.png", compress_level=1)
            for key in guides.get(frame, []):
                Image.fromarray(image).resize(p.canvas.at(960), Image.Resampling.LANCZOS).save(
                    run / "work" / f"guide-{key}.jpg", quality=94
                )
            if not preview and frame == poster:
                slide = image.copy()
                for a, b, pix, x, y, kind, *_ in layers.events:
                    if kind == "hero" and a <= t < b:
                        from .overlay import blend

                        blend(slide, pix, x, y)
                Image.fromarray(slide).resize(p.canvas.at(1600), Image.Resampling.LANCZOS).save(
                    run / "work/poster.jpg", quality=94
                )
            layers.apply(image, t)
            tail = p.data.get("end_fade", 0.28)
            if tail and t > p.duration - tail:
                image = cv2.convertScaleAbs(
                    image, alpha=1 - smooth((t + 1 / FPS - p.duration + tail) / tail)
                )
            count += 1
            yield image
    require(count == stop - start, "Video count diverged")


def encode(p, run, layers):
    cv2.setNumThreads(3)
    target = run / "delivery"
    main = target / "film-4k.mp4"
    mobile = target / "film-1080p.mp4"
    W, H = p.canvas.size
    FPS = p.canvas.fps
    enc = choose(3840, fps=FPS, vertical=p.canvas.vertical)
    second = choose(1920, fps=FPS, vertical=p.canvas.vertical)
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-nostdin",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(run / "work/mix.wav"),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-filter_threads",
        "3",
        "-vf",
        "scale=iw:ih:in_range=pc:out_range=tv:out_color_matrix=bt709:flags=bicubic,format=yuv420p,setsar=1",
        *options(enc, 3840, FPS),
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-ar",
        "48000",
        *TAG,
        str(main),
    ]
    with sp.Popen(args, stdin=sp.PIPE) as encoder:
        try:
            for img in stream(p, run, layers):
                encoder.stdin.write(memoryview(img).cast("B"))
            encoder.stdin.close()
            require(encoder.wait() == 0, "4K encoder failed")
        finally:
            if encoder.poll() is None:
                encoder.terminate()
    cmd(
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-nostdin",
        "-n",
        "-i",
        main,
        "-map",
        "0:v",
        "-map",
        "0:a",
        "-vf",
        f"scale={W // 2}:{H // 2}:flags=lanczos",
        "-filter_threads",
        "3",
        *options(second, 1920, FPS),
        "-c:a",
        "copy",
        *TAG,
        mobile,
    )
    dump(run / "qc/codecs.json", [enc, second])
