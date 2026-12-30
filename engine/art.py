"""Optical type and face-sized annotation sprites, designed in 1920 x 1080 units."""

import math
from functools import lru_cache

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

from .overlay import blend
from .paths import HOME, H, W, require
from .project import unit


def smooth(x):
    x = min(1.0, max(0.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


@lru_cache(64)
def font(name, size, weight):
    f = ImageFont.truetype(str(HOME / "fonts" / (name + ".ttf")), size)
    f.set_variation_by_axes([weight, 35] if name == "book" else [weight])
    return f


@lru_cache(5)
def charset(name):
    with TTFont(str(HOME / "fonts" / (name + ".ttf"))) as f:
        return set(f.getBestCmap())


def text(style, txt, size, role="sans", weight=500, tone="porcelain", outline=0, shadow=False):
    name = style["faces"][role]
    missing = [c for c in txt if ord(c) not in charset(name)]
    require(txt.strip() and not missing, f"Empty text or unsupported glyph: {missing}")
    f = font(name, round(size), weight)
    box = f.getbbox(txt, stroke_width=outline)
    pad = round(size * 0.20) if shadow else 2
    p = Image.new("RGBA", (box[2] - box[0] + 2 * pad, box[3] - box[1] + 2 * pad))
    ImageDraw.Draw(p).text(
        (pad - box[0], pad - box[1]),
        txt,
        font=f,
        fill=style["palette"][tone],
        stroke_width=outline,
        stroke_fill=(35, 26, 25, 170),
    )
    if shadow:
        a = Image.new("RGBA", p.size, (20, 14, 14, 0))
        a.putalpha(p.getchannel("A").filter(ImageFilter.GaussianBlur(size * 0.065)))
        a.alpha_composite(p)
        p = a
    return p


def label(
    p,
    style,
    x,
    y,
    txt,
    size,
    maxw,
    role="sans",
    weight=500,
    tone="porcelain",
    center=False,
    shadow=False,
):
    sprite = text(
        style, txt, size, role, weight, tone, round(size * 0.012) if shadow else 0, shadow
    )
    X = round(x - sprite.width / 2) if center else round(x)
    Y = round(y - sprite.height / 2)
    require(
        sprite.width <= maxw
        and X >= 0
        and Y >= 0
        and X + sprite.width <= p.width
        and Y + sprite.height <= p.height,
        "Text overflow. Shorten this group: " + txt,
    )
    p.alpha_composite(sprite, (X, Y))


def ground(style, w=W, h=H):
    base = np.asarray(ImageColor.getrgb(style["palette"]["paper"]), dtype="f")
    y, x = np.mgrid[0:h, 0:w].astype("f")
    x /= w
    y /= h
    z = (
        19 * np.exp(-(((x * 0.79 + y * 0.45 - 0.32) / 0.32) ** 2))
        + 12 * np.exp(-((x - 0.82) ** 2 + (y - 0.26) ** 2) / 0.15)
        - 6 * y
    )
    z += (
        1.9 * np.sin(x * 6 + y * 5)
        + np.random.default_rng(72).standard_normal(z.shape, dtype="f") * 1.43
    )
    a = base + z[:, :, None] * np.array([1, 0.87, 0.83], "f")
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8")).convert("RGBA")


def shade(w, h, side):
    v, u = np.ogrid[0:h, 0:w]
    if side == "bottom":
        alpha = np.broadcast_to(145 * (v / h) ** 1.3, (h, w))
    else:
        alpha = 151 * (1 - u / w) ** 1.35 * np.sin(math.pi * v / h) ** 0.52
        if side == "right":
            alpha = alpha[:, ::-1]
    p = Image.new("RGBA", (w, h), (26, 19, 18, 0))
    p.putalpha(Image.fromarray(alpha.astype("uint8")))
    return p


def flower(rx, ry, tilt, color, strength):
    require(1 <= min(rx, ry) and max(rx, ry) < W / 2 and 0 < strength <= 0.65, "Invalid mist")
    a = math.radians(tilt)
    r = math.ceil(1.09 * max(rx, ry))
    v = np.arange(-r, r + 1, dtype="f")
    xx = v[None, :] * math.cos(a) + v[:, None] * math.sin(a)
    yy = -v[None, :] * math.sin(a) + v[:, None] * math.cos(a)
    xx += 0.06 * rx * (yy / ry) ** 2
    m = np.maximum(0, 1 - (xx / rx) ** 2 - (yy / ry) ** 2) ** 1.25
    p = Image.new("RGBA", m.shape, color)
    p.putalpha(Image.fromarray(np.rint(m * strength * 255).astype("uint8")))
    return p


def marker(style, spec):
    x, y = unit(spec["point"])
    k = spec["kind"]
    cfg = style["marks"]
    X, Y = round(x * W), round(y * H)
    color = style["palette"]["ivory"]
    if k == "mist":
        rx, ry = unit(spec["radius"])
        p = flower(
            rx * W, ry * H, spec.get("tilt", 0), style["palette"]["rose"], cfg["mist_opacity"]
        )
        return p, X - p.width // 2, Y - p.height // 2
    if k == "ring":
        r = round(spec.get("radius", 0.012) * H)
        require(8 <= r <= H // 12, "Check point size")
        p = Image.new("RGBA", (r * 2 + 20,) * 2)
        pen = ImageDraw.Draw(p)
        for i, c in [(11, (58, 35, 32, 104)), (5, color)]:
            pen.ellipse((10, 10, 10 + 2 * r, 10 + 2 * r), outline=c, width=i)
        return p, X - r - 10, Y - r - 10
    require(k in ("arrow", "guide", "line"), "Unknown layer " + k)
    points = [
        (round(a * W), round(b * H))
        for a, b in map(unit, [spec["point"], *spec.get("via", []), spec["to"]])
    ]
    u = min(t[0] for t in points) - 46
    v = min(t[1] for t in points) - 46
    p = Image.new("RGBA", (max(t[0] for t in points) - u + 46, max(t[1] for t in points) - v + 46))
    pen = ImageDraw.Draw(p)

    def draw(a, b, width):
        for off, c, wi in [(3, (60, 40, 36, 115), width + 3), (0, color, width)]:
            pen.line([(x - u, y - v + off) for x, y in (a, b)], fill=c, width=wi)

    total = 0
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        require(length > 1, "Zero length line")
        total += length
        if k == "guide":
            n = max(1, round(length / 42))
            for j in range(n):
                draw(
                    *[tuple(a[i] + (b[i] - a[i]) * t / n for i in (0, 1)) for t in (j, j + 0.57)],
                    4,
                )
        else:
            draw(a, b, round(cfg["stroke"] * 2))
    if k == "arrow":
        require(total <= W * cfg["max_arrow"], "Arrow too long for a facial cue")
        angle = math.atan2(b[1] - a[1], b[0] - a[0])
        for t in [angle + 0.49, angle - 0.49]:
            size = min(length * 0.32, 34)
            draw(
                b, (b[0] - size * math.cos(t), b[1] - size * math.sin(t)), round(cfg["stroke"] * 2)
            )
    return p, u, v


class Layers:
    def __init__(self, project):
        self.p = project
        self.s = s = project.style
        self.events = []
        d = project.data
        typ = s["type"]
        for a, b, txt in project.cues:
            tile = text(
                s,
                txt,
                typ["subtitle"] * 2,
                weight=typ["subtitle_weight"],
                tone="text",
                outline=2,
                shadow=True,
            )
            require(tile.width <= W - 210, "Subtitle too wide: " + txt)
            self.add(
                a,
                b,
                tile,
                round((W - tile.width) / 2),
                round(typ["subtitle_cy"] * 2 - tile.height / 2),
                "sub",
                0,
            )
        self.veil = np.asarray(shade(W, 480, "bottom"))
        hero = d.get("hero")
        if hero:
            end = hero["duration"]
            pad = shade(1760, 1940, "left")
            label(
                pad, s, 155, 650, d["author"] + "   /   " + hero["kicker"], 76, 1460, "serif", 540
            )
            pen = ImageDraw.Draw(pad)
            if hero.get("number"):
                label(pad, s, 132, 1080, hero["number"], 642, 459, "display", 440, "accent")
                label(pad, s, 625, 876, hero["unit"], 139, 400, "serif")
                pen.line((1040, 875, 1480, 875), fill=s["palette"]["accent"], width=3)
                label(pad, s, 618, 1190, d["title"], typ["heading"] * 2, 1100, "serif", 540)
            else:
                label(pad, s, 145, 1000, d["title"], typ["heading"] * 2, 1520, "serif", 540)
            self.add(0, end, pad, 0, 0, "hero", 0.36)
        for j, step in enumerate(d.get("steps", []), 1):
            start = step["at"]
            end = min(
                project.duration, start + step.get("duration", s["motion"]["chapter_seconds"])
            )
            pad = Image.new("RGBA", (1180, 195))
            label(pad, s, 24, 94, f"{j:02d}", 94, 155, "display", 520, "accent", shadow=True)
            ImageDraw.Draw(pad).line((183, 95, 283, 95), fill=s["palette"]["accent"], width=3)
            label(pad, s, 320, 94, step["label"], typ["chapter"] * 2, 829, weight=500, shadow=True)
            self.add(start, end, pad, 128, 91, "chapter")
        for spec in d.get("layers", []):
            a, b = spec["span"]
            k = spec["kind"]
            x, y = unit(spec["point"])
            if k == "note":
                lines = spec["text"].split("\n")
                require(1 <= len(lines) <= 3, "Split this footnote")
                h = spec.get("heading")
                tile = Image.new("RGBA", (1370, 185 + 145 * len(lines)))
                if h:
                    label(
                        tile,
                        s,
                        20,
                        80,
                        h,
                        typ["note"] * 2,
                        1320,
                        weight=540,
                        tone="warm",
                        shadow=True,
                    )
                for j, ln in enumerate(lines):
                    label(
                        tile,
                        s,
                        18,
                        (235 if h else 85) + 145 * j,
                        ln,
                        typ["label"] * 2,
                        1320,
                        weight=490,
                        shadow=True,
                    )
                box = tile.getbbox()
                X, Y = round(x * W) - 18 + box[0], round(y * H) - 80 + box[1]
                tile = tile.crop(box)
                depth = tile.height + 470
                right = x > 0.5
                self.add(
                    a,
                    b,
                    shade(1560, depth, "right" if right else "left"),
                    W - 1560 if right else 0,
                    min(H - depth, max(0, Y - 235)),
                    "wash",
                )
            else:
                tile, X, Y = marker(s, spec)
            tx, ty = unit(spec.get("end_point", [x, y]))
            self.add(
                a, b, tile, X, Y, k, spec.get("fade"), (round((tx - x) * W), round((ty - y) * H))
            )
        self.check()

    def add(self, a, b, tile, x, y, k, fade=None, delta=(0, 0)):
        require(0 <= a < b <= self.p.duration and b - a >= 0.039, "Invalid layer time: " + k)
        if fade is None:
            fade = self.s["motion"]["fade"]
        require(fade >= 0, "Negative fade")
        self.events.append((a, b, np.asarray(tile), x, y, k, min(fade, (b - a) / 2), *delta))

    def check(self):
        self.rects = []
        for a, b, tile, x, y, k, f, u, v in self.events:
            h, w = tile.shape[:2]
            l, t, r, bot = min(x, x + u), min(y, y + v), max(x, x + u) + w, max(y, y + v) + h
            require(
                l >= 0 and t >= 0 and r <= W and bot <= H,
                f"4K bound: {k} @ {a} [{l},{t},{r},{bot}]",
            )
            if k not in ("wash", "hero"):
                for prev in self.rects:
                    if prev["kind"] in ("wash", "hero") or a >= prev["to"] or prev["from"] >= b:
                        continue
                    if not ({k, prev["kind"]} & {"note", "chapter", "sub"}):
                        continue
                    a0, b0, a1, b1 = prev["rect"]
                    require(
                        r <= a0 or a1 <= l or b0 >= bot or b1 <= t,
                        f"Overlapping UI: {k} / {prev['kind']} @ {a}",
                    )
                for zone in self.p.data.get("protect", []):
                    if zone["span"][0] >= b or zone["span"][1] <= a:
                        continue
                    x0, y0, x1, y1 = zone["rect"]
                    require(
                        r <= x0 * W or l >= x1 * W or t >= y1 * H or bot <= y0 * H,
                        "Annotation obstructs protected tool",
                    )
            self.rects.append({"kind": k, "from": a, "to": b, "rect": [l, t, r, bot]})

    def apply(self, img, t, card=False):
        for a, b, p, x, y, k, fade, u, v in self.events:
            if not a <= t < b or k == "sub" or (card and k in ("hero", "note", "wash", "chapter")):
                continue
            factor = smooth((t - a) / (b - a))
            alpha = smooth(min(t - a, b - t) / fade) if fade and not card else 1.0
            if k == "hero" and t < fade:
                alpha = 0.72 + 0.28 * alpha
            blend(img, p, x + round(factor * u), y + round(factor * v), alpha)
        if not card:
            for a, b, p, x, y, k, *_ in self.events:
                if k == "sub" and a <= t < b:
                    blend(img, self.veil, 0, H - 480)
                    blend(img, p, x, y)
                    break
        return img
