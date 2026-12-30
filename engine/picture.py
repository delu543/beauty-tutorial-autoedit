"""Stream real source frames, compose at 4K, remux once, preserve one AAC track."""

import math
import subprocess as sp

import cv2
import numpy as np
from PIL import Image

from .art import Layers, smooth
from .boards import board
from .codec import TAG, choose, options
from .paths import FPS, H, W, cmd, dump, require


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


def source_frames(p, m):
    key = m["src"]
    track = next(t for t in p._probes[key]["streams"] if t["codec_type"] == "video")
    # Normalize frame cadence, then select the editorial crop before resizing.
    mat = track.get("color_space")
    matrix = ":in_color_matrix=" + mat if mat in ("bt709", "bt470bg", "smpte170m") else ""
    zoom = m.get("zoom", 1)
    fx, fy = m.get("focus", [0.5, 0.5])
    ratio = W / H
    crop = f"crop=w='min(iw,ih*{ratio})/{zoom}':h='min(ih,iw/{ratio})/{zoom}':x='clip(iw*{fx}-ow/2,0,iw-ow)':y='clip(ih*{fy}-oh/2,0,ih-oh)'"
    vf = (
        f"fps={FPS},"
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
        str(m["start"]),
        "-i",
        str(p.media[key]),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-filter_threads",
        "3",
        "-vf",
        vf,
        "-frames:v",
        str(m["frames"]),
        "-f",
        "rawvideo",
        "-",
    ]
    lut = grade(m.get("grade", {}))
    with sp.Popen(args, stdout=sp.PIPE, bufsize=2**20) as proc:
        try:
            for i in range(m["frames"]):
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
            f.thumbnail((1280, 720))
            f.save(
                run / "qc" / f"plate-{sorted(used).index(key):02d}-{int(100 * t)}.jpg", quality=95
            )
    dump(run / "qc/alignment.json", report)
    return layers


def stream(p, run, layers):
    previous = None
    count = 0
    cards = {}
    guides = {}
    for i, n in enumerate(p.data["cards"], 1):
        cards.setdefault(math.floor(n["at"] * FPS + 1e-6), []).append(i)
    for i, n in enumerate(p.data["chapters"]):
        if n.get("guide"):
            guides.setdefault(int((n["start"] + n["end"]) * FPS / 2), []).append(i)
    hero_end = p.data.get("hero", {}).get("duration", 0.5)
    poster = min(p.frames - 1, round(0.58 * FPS * hero_end))
    for m in p.shots:
        total = m["frames"]
        fade = round(m.get("dissolve", 0) * FPS)
        if "board" in m:
            make = board(p, m["board"], [])
            src = (make(j / max(1, total - 1)) for j in range(total))
        else:
            src = source_frames(p, m)
        for j, rgb in enumerate(src):
            pos = j / max(1, total - 1)
            image = reframe(rgb, m, pos)
            if j < fade:
                k = smooth((j + 1) / (fade + 1))
                image = cv2.addWeighted(previous, 1 - k, image, k, 0)
            if j == total - 1:
                previous = image.copy()
            t = count / FPS
            if count in cards:
                clean = layers.apply(image.copy(), t, True)
                for key in cards[count]:
                    Image.fromarray(clean).save(run / "work" / f"card-{key}.png", compress_level=1)
            for key in guides.get(count, []):
                Image.fromarray(image).resize((960, 540), Image.Resampling.LANCZOS).save(
                    run / "work" / f"guide-{key}.jpg", quality=94
                )
            if count == poster:
                slide = image.copy()
                for a, b, pix, x, y, kind, *_ in layers.events:
                    if kind == "hero" and a <= t < b:
                        from .overlay import blend

                        blend(slide, pix, x, y)
                Image.fromarray(slide).resize((1600, 900), Image.Resampling.LANCZOS).save(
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
    require(count == p.frames, "Video count diverged")


def encode(p, run, layers):
    cv2.setNumThreads(3)
    target = run / "delivery"
    main = target / "film-4k.mp4"
    mobile = target / "film-1080p.mp4"
    enc = choose(W)
    second = choose(1920)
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
        *options(enc, W),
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
        "scale=1920:1080:flags=lanczos",
        "-filter_threads",
        "3",
        *options(second, 1920),
        "-c:a",
        "copy",
        *TAG,
        mobile,
    )
    dump(run / "qc/codecs.json", [enc, second])
