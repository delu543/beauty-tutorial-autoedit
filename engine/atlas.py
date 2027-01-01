"""Original moving storyboards for editorial decisions. Never an effect or a customer plate."""

import html
import math
import re
import subprocess as sp
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .art import font, smooth
from .paths import ROOT, external, read, require, sha, within

FPS = 16
DURATION = 5
W, H = 640, 360


@lru_cache(1)
def cases():
    return {r["id"]: r for r in read(ROOT / "assets/studies.json")}


def recommend(text, kind):
    weights = {"presence": 2, "silence": 2, "condition": 2, "close": 1}
    if kind == "course":
        weights["lesson"] = 12
    if kind == "talk":
        weights.update(close=4, condition=5)
    ranked = sorted(
        cases().values(),
        key=lambda row: (
            -(
                weights.get(row["id"], 0)
                + 3 * min(3, len(set(re.findall(row["match"], text))))
            )
        ),
    )
    return [dict(id=r["id"], name=r["name"], check=r["check"]) for r in ranked[:4]]


def line(points):
    start = points[0]
    result = [start]
    for i in range(1, len(points), 3):
        a, b, c = points[i : i + 3]
        for u in np.linspace(0.04, 1, 25):
            result.append(
                tuple(
                    round(
                        (1 - u) ** 3 * x
                        + 3 * u * (1 - u) ** 2 * y
                        + 3 * u * u * (1 - u) * z
                        + u**3 * w
                    )
                    for x, y, z, w in zip(start, a, b, c)
                )
            )
        start = c
    return result


def feather(im, x, y, rx, ry, color, strength, tilt=0):
    size = 4 * max(rx, ry)
    tile = Image.new("L", (size, size))
    h = size // 2
    ImageDraw.Draw(tile).ellipse((h - rx, h - ry, h + rx, h + ry), strength)
    tile = tile.filter(ImageFilter.GaussianBlur(max(2, ry * 0.49)))
    if tilt:
        tile = tile.rotate(tilt)
    im.paste(color, (x - h, y - h, x + h, y + h), tile)


@lru_cache(4)
def portrait(blink=False, smile=False):
    # A constructed face chart. Points are in the diagram's own drawing, never project coordinates.
    y, x = np.mgrid[:800, :1280]
    light = np.exp(-(((x - 270) / 550) ** 2 + ((y - 370) / 650) ** 2))
    base = np.stack([48 + 87 * light, 38 + 68 * light, 38 + 58 * light], axis=-1)
    im = Image.fromarray(np.uint8(base))
    g = ImageDraw.Draw(im)
    ink = "#4c302e"

    def fill(color, *ps):
        g.polygon(line(ps), color)

    def stroke(color, w, *ps):
        g.line(line(ps), color, width=w, joint="curve")

    fill(
        "#261d21",
        (285, 790),
        (424, 590),
        (276, -32),
        (619, 3),
        (982, -37),
        (886, 652),
        (1024, 790),
    )
    fill(
        "#b77964",
        (524, 485),
        (560, 675),
        (476, 620),
        (304, 706),
        (261, 735),
        (255, 772),
        (250, 800),
        (514, 807),
        (766, 806),
        (1030, 800),
        (1015, 647),
        (847, 691),
        (768, 613),
        (730, 580),
        (752, 512),
        (762, 484),
    )
    fill(
        "#965847",
        (528, 496),
        (554, 672),
        (620, 697),
        (704, 606),
        (758, 534),
        (772, 474),
        (754, 461),
    )
    feather(im, 580, 673, 66, 105, (248, 189, 149), 122, 25)
    fill(
        "#28262b",
        (196, 800),
        (246, 687),
        (322, 678),
        (424, 657),
        (527, 746),
        (722, 768),
        (870, 649),
        (998, 690),
        (1048, 739),
        (1087, 800),
    )
    stroke("#dcb795", 2, (440, 672), (539, 738), (719, 752), (854, 665))
    for side in [-1, 1]:
        a = 640 + side * 222
        g.ellipse((a - 27, 306, a + 27, 427), fill="#c38068")
        g.ellipse((a - 17, 411, a - 3, 425), fill="#f5debd")
    outline = [
        (640, 73),
        (437, 58),
        (392, 190),
        (432, 370),
        (446, 474),
        (559, 597),
        (640, 597),
        (721, 597),
        (834, 474),
        (848, 370),
        (888, 190),
        (843, 62),
        (640, 73),
    ]
    mask = Image.new("L", im.size)
    ImageDraw.Draw(mask).polygon(line(outline), 255)
    skin = np.exp(-(((x - 599) / 202) ** 2 + ((y - 336) / 409) ** 2))
    pigment = np.stack([178 + 67 * skin, 110 + 85 * skin, 83 + 81 * skin], axis=-1)
    im.paste(Image.fromarray(np.uint8(pigment)), (0, 0), mask)
    feather(im, 578, 212, 64, 50, (252, 214, 178), 75)
    for side in [-1, 1]:

        def at(u, v, side=side):
            return (640 + u * side, v)

        def arc(color, w, *pairs):
            stroke(color, w, *(at(*p) for p in pairs))

        def lid(color, *pairs):
            fill(color, *(at(*p) for p in pairs))

        eye = 640 + side * 109
        feather(im, eye, 310, 70, 37, (117, 62, 49), 76, side * 6)
        feather(im, eye + side * 19, 389, 56, 33, (173, 69, 71), 81, side * 20)
        feather(im, eye + side * 2, 371, 42, 8, (255, 222, 187), 120, side * 14)
        lid(
            "#52372e",
            (39, 273),
            (78, 253),
            (122, 227),
            (191, 273),
            (121, 246),
            (105, 271),
            (43, 284),
            (40, 282),
            (38, 278),
            (39, 273),
        )
        for n in range(18):
            u = 41 + n * 6
            v = 272 - round(17 * math.sin(n / 20 * math.pi))
            arc(
                "#674032",
                1,
                (u, v + 6),
                (u + 3, v - 2),
                (u + 9, v - 6),
                (u + 14, v - 6),
            )
        arc("#955d4c", 2, (54, 315), (82, 277), (134, 286), (166, 311))
        if blink:
            arc("#42262a", 5, (51, 323), (84, 343), (142, 341), (170, 313))
            continue
        lid(
            "#f9e4d2",
            (50, 326),
            (74, 302),
            (125, 291),
            (165, 316),
            (135, 344),
            (75, 342),
            (50, 326),
        )
        g.ellipse(
            (eye - 17, 304, eye + 17, 338), fill="#493129", outline="#2d2021", width=2
        )
        g.ellipse((eye - 10, 308, eye + 10, 329), fill="#211a1e")
        g.ellipse((eye - 8, 310, eye - 2, 316), fill="#fff8e5")
        arc(ink, 2, (51, 326), (86, 342), (135, 344), (165, 316))
        arc(
            "#322022",
            5,
            (50, 326),
            (82, 296),
            (121, 299),
            (152, 311),
            (162, 316),
            (171, 313),
            (181, 308),
        )
        for n in range(9):
            u = 118 + n * 6
            v = 305 + min(10, n * 2)
            arc("#372427", 2, (u, v), (u + 4, v + 1), (u + 9, v - 5), (u + 11, v - 9))
        arc("#ac6e58", 1, (53, 346), (74, 361), (125, 355), (149, 342))
        arc("#945242", 2, (37, 389), (54, 413), (24, 413), (15, 411))
        arc("#7d473f", 3, (37, 410), (23, 402), (16, 418), (6, 417))
    feather(im, 635, 355, 12, 54, (253, 223, 190), 97)
    feather(im, 646, 399, 18, 7, (255, 226, 196), 120)
    corner = 466 if smile else 482
    fill(
        "#a84f51",
        (562, corner),
        (592, 482),
        (614, 449),
        (640, 467),
        (669, 453),
        (674, 471),
        (718, corner),
        (688, 502),
        (692, 516),
        (640, 520),
        (584, 518),
        (600, 496),
        (562, corner),
    )
    stroke(
        "#703336",
        3,
        (562, corner),
        (599, 477),
        (624, 490),
        (640, 486),
        (671, 492),
        (691, 478),
        (718, corner),
    )
    stroke("#e29283", 3, (606, 504), (631, 510), (649, 511), (660, 505))
    stroke(
        "#2b1f23",
        28,
        (410, 298),
        (408, 188),
        (511, 186),
        (604, 95),
        (731, 71),
        (814, 151),
        (866, 263),
    )
    fill(
        "#291e22",
        (382, 279),
        (373, -42),
        (553, 1),
        (646, 0),
        (747, 0),
        (889, 75),
        (881, 295),
        (833, 167),
        (720, 85),
        (602, 110),
        (527, 169),
        (474, 190),
        (382, 279),
    )
    for i in range(9):
        stroke(
            "#483032", 1, (371 + i * 3, 321), (378, 137), (535, 184), (594 + i * 4, 70)
        )
    grain = np.random.default_rng(92).normal(0, 1.95, (800, 1280, 1))
    return Image.fromarray(np.uint8(np.clip(np.asarray(im) + grain, 0, 255)))


def panel(im, box, alpha=230):
    patch = Image.new("RGBA", (box[2] - box[0], box[3] - box[1]), (45, 34, 36, alpha))
    im.paste(patch, box, patch)


def box_text(im, point, text, size=19, col="#fff7eb", weight=510, anchor="mm"):
    ImageDraw.Draw(im).text(
        point,
        text,
        anchor=anchor,
        font=font("sans", size, weight),
        fill=col,
        stroke_width=1,
        stroke_fill="#563f3b",
    )


def frame(key, good, t):
    x, y, z = 640, 365, 1.0
    row = cases()[key]
    caption = row["line"]
    wink = (0.45 < t < 0.62 or 3.76 < t < 3.9) and key in ("presence", "close")
    im = portrait(wink, key in ("presence", "close") and t > 2.6).copy()
    g = ImageDraw.Draw(im)
    if key == "presence":
        if not good:
            x, y, z = 750, 316, 3.5
        else:
            z += 0.035 * smooth(t / 5)
    elif key == "jaw":
        stroke = line([(471, 471), (509, 518), (594, 591), (644, 587)])
        g.line(stroke, "#eac0a0", 6)
        if good:
            framing = smooth(t / 0.9) * smooth((5 - t) / 1.3)
            x, y, z = 640 - 64 * framing, 365 + 141 * framing, 1.02 + 0.56 * framing
        else:
            x, y, z = 507, 391, 3.48
    elif key == "reveal":
        x, y, z = 717, 342, 2.92
    elif key == "close":
        z = 1.65 - 0.64 * smooth((t - 1) / 2)
    elif key == "lesson":
        x, y, z = (699, 325, 2.4) if t < 2 else (766, 347, 3.2)
    elif key in ("mist", "condition", "silence", "load"):
        x, y, z = 693, 391, 1.75

    def transform(a, b):
        return round(W / 2 + (a - x) * z * 0.5), round(H / 2 + (b - y) * z * 0.5)

    im = im.transform(
        (W, H),
        Image.Transform.AFFINE,
        (2 / z, 0, x - W / z, 0, 2 / z, y - H / z),
        Image.Resampling.BILINEAR,
        fillcolor="#463734",
    )
    g = ImageDraw.Draw(im)
    accent = "#f7dbb3"
    if key in ("mist", "silence", "condition", "reveal", "load"):
        eye = key == "reveal"
        cheek = (750, 392)
        cx, cy = transform(*((697, 326) if eye else cheek))
        if key == "mist":
            if not good:
                g.ellipse(
                    (cx - 55, cy - 32, cx + 55, cy + 32),
                    fill="#e56272",
                    outline="#f6d652",
                    width=5,
                )
            elif 0.8 < t < 3.2:
                feather(
                    im,
                    cx,
                    cy,
                    47,
                    23,
                    (195, 63, 80),
                    round(91 * smooth((t - 0.8) / 0.52) * smooth((3.2 - t) / 0.6)),
                    23,
                )
                if 1.12 < t < 2.88:
                    for a in range(0, 360, 13):
                        pts = []
                        for b in (a, a + 6):
                            u = math.radians(b)
                            pts.append(
                                (
                                    cx + 49 * math.cos(u) + 9 * math.sin(u),
                                    cy - 17 * math.cos(u) + 23 * math.sin(u),
                                )
                            )
                        g.line(pts, fill="#f9e0cf", width=1)
                    g.line((cx - 22, cy + 7, cx + 25, cy - 10), fill=accent, width=1)
        else:
            u = (0.25 if t < 2.5 else 4.82) if key == "silence" and not good else t
            approach = smooth((u - 0.55) / 0.95) - smooth((u - 3.34) / 0.94)
            away = smooth((u - 1.84) / 0.26) - smooth((u - 2.1) / 0.3)
            pull = (0 if eye else 30) * smooth((u - 2.61) / 0.69)
            dx = round(cx + (1 - approach) * 235 + away * 26 - pull)
            dy = round(cy + (1 - approach) * 238 + away * 35)
            if u > 1.5 and not eye:
                feather(im, cx - round(pull * 0.4), cy, 28, 16, (174, 62, 70), 85, 15)
            if eye:
                if not good:
                    g.line(
                        (
                            min(dx, cx + 30),
                            min(dy, cy + 10),
                            min(dx, cx + 30) + 188,
                            min(dy, cy + 10) - 47,
                        ),
                        "#edc752",
                        6,
                    )
                elif 3.72 < u < 4.79:
                    g.line((cx - 27, cy + 25, cx - 6, cy + 7), "#773d35", 4)
                    g.line((cx - 27, cy + 25, cx - 6, cy + 7), accent, 2)
                    g.ellipse(
                        (cx - 6, cy - 6, cx + 6, cy + 6), outline="#773d35", width=2
                    )
                    g.ellipse(
                        (cx - 4, cy - 4, cx + 4, cy + 4), outline="#fff3d9", width=2
                    )
            r = 9 if eye else 23
            if key == "load":
                g.ellipse(
                    (dx - 30, dy - 40, dx + 30, dy + 39),
                    fill="#dcac96",
                    outline="#eed6ba",
                    width=2,
                )
                g.arc(
                    (dx - 23, dy - 26, dx + 21, dy + 24), 171, 317, "#bb8068", width=5
                )
            else:
                g.line((dx + r, dy + r, dx + 189, dy + 189), "#32242a", r)
                g.line((dx, dy, dx + 2 * r, dy + 2 * r), "#cbab81", r + 3)
                g.ellipse((dx - r, dy - r, dx + r, dy + r), fill="#533331")
                g.arc(
                    (dx - r + 3, dy - r + 3, dx + r, dy + r),
                    116,
                    284,
                    "#926357",
                    width=4,
                )
        if key == "condition" and not good:
            caption = "就这样带"
        if key == "load":
            if good and t >= 3.8:
                caption = "选色的时候，先看冷暖"
            if not good or t >= 3.8:
                panel(im, (18, 57, 232, 268))
                for i in range(3):
                    for j in range(1 if good else 3):
                        a, b = 37 + 61 * i, 134 + 38 * j if good else 105 + 38 * j
                        g.rectangle(
                            (a, b, a + 51, b + 30),
                            fill=(
                                243 - 16 * j,
                                187 - 17 * j + 7 * i,
                                168 - 13 * j - 12 * i,
                            ),
                        )
                box_text(im, (120, 81), "先比色调", 18)
                if not good:
                    box_text(im, (124, 241), "再比明度", 18)
    if key == "lesson":
        px, py = transform(692, 326) if good or t < 2 else (312, 181)
        g.ellipse((px - 8, py - 8, px + 8, py + 8), outline="#573030", width=2)
        g.ellipse((px - 6, py - 6, px + 6, py + 6), outline=accent, width=2)
        if good:
            box_text(
                im, (28, 44), "示范 A" if t < 2 else "换位 B", 18, accent, anchor="lm"
            )
    if key == "close" and not good and t >= 1.38:
        g.rectangle((0, 0, W, H), fill="#f2e6d5")
        g.text(
            (320, 135),
            "步骤回顾",
            font=font("serif", 32, 600),
            fill="#503234",
            anchor="mm",
        )
        g.text(
            (320, 209),
            "观察   /   判断   /   自测",
            font=font("sans", 24, 480),
            fill="#624c41",
            anchor="mm",
        )
    if key == "silence" and t < 2.25:
        caption = ""
    if t > 4.5:
        caption = ""
    if caption:
        box_text(im, (W // 2, 317), caption, 22)
    return im


def pair(key, t):
    out = Image.new("RGB", (2 * W, H), "#261f23")
    for i in (0, 1):
        out.paste(frame(key, bool(i), t), (i * W, 0))
    return out


def movie(key, target):
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W * 2}x{H}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-preset",
        "fast",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(target),
    ]
    with sp.Popen(args, stdin=sp.PIPE) as proc:
        try:
            for i in range(FPS * DURATION):
                proc.stdin.write(pair(key, i / FPS).tobytes())
        finally:
            proc.stdin.close()
        require(proc.wait() == 0, "Reference render failed")


def study(base, motion=False, case=None):
    from .preferences import locked

    base = external(base)
    require((base / "engine-lock.json").is_file(), "先用 init 或 intake 建立本地工程")
    catalog = cases()
    require(case is None or case in catalog, "Unknown reference case")
    notes = within(base, "notes")
    tag = sha(ROOT / "release.json")[:12]
    suffix = ("film" if motion else "still") + "-" + (case or "all")
    parent = within(notes, "atlas")
    parent.mkdir(exist_ok=True)
    target = within(parent, tag + "-" + suffix)
    with locked(notes):
        if target.exists():
            meta = read(target / "receipt.json")
            require(
                all(sha(within(target, n)) == v for n, v in meta.items()),
                "参照文件已变化，请保留旧件并在新工程恢复",
            )
        else:
            with TemporaryDirectory(dir=parent) as tmp:
                tree = Path(tmp) / "new"
                tree.mkdir()
                blocks = []
                for j, (key, row) in enumerate(catalog.items(), 1):
                    if case and case != key:
                        continue
                    image = pair(key, row["key"])
                    card = Image.new("RGB", (1280, 482), "#292124")
                    card.paste(image, (0, 0))
                    for k, (x, title) in enumerate(
                        ((30, row["weak"]), (670, row["strong"]))
                    ):
                        box_text(
                            card,
                            (x, 396),
                            ("A   /   " if not k else "B   /   ") + title,
                            23,
                            anchor="lm",
                        )
                    box_text(card, (30, 446), row["check"], 21, "#ebcfac", anchor="lm")
                    card.save(tree / (key + ".jpg"), quality=95, subsampling=0)
                    if motion:
                        movie(key, tree / (key + ".mp4"))
                    media = (
                        f'<video controls loop muted playsinline preload="metadata" src="{key}.mp4"></video>'
                        if motion
                        else f'<img src="{key}.jpg" alt="左右对照">'
                    )
                    b = {k: html.escape(str(v)) for k, v in row.items()}
                    blocks.append(f"""<article id="{key}"><small>{j:02}　/　{b["when"]}</small><h2>{b["name"]}</h2>
                    <div class="pair"><span>A　{b["weak"]}</span><strong>B　{b["strong"]}</strong></div>
                    {media}<p>{b["beats"]}</p><em>{b["check"]}</em><p class="edge">{b["exception"]}</p></article>""")
                page = (
                    (ROOT / "assets/studies.html")
                    .read_text(encoding="utf8")
                    .replace("<!--cases-->", "\n".join(blocks))
                )
                (tree / "index.html").write_text(page, encoding="utf8")
                from .paths import dump

                dump(tree / "receipt.json", {f.name: sha(f) for f in tree.iterdir()})
                tree.rename(target)
    print(target / "index.html")
    return target
