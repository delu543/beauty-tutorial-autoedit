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


def text(
    style, txt, size, role="sans", weight=500, tone="porcelain", outline=0, shadow=False
):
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
        style,
        txt,
        size,
        role,
        weight,
        tone,
        round(size * 0.012) if shadow else 0,
        shadow,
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
    require(
        1 <= min(rx, ry) and max(rx, ry) < W / 2 and 0 < strength <= 0.65,
        "Invalid mist",
    )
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


def marker(style, spec, size=(W, H)):
    W, H = size
    x, y = unit(spec["point"])
    k = spec["kind"]
    cfg = style["marks"]
    X, Y = round(x * W), round(y * H)
    color = style["palette"]["ivory"]
    if k == "mist":
        rx, ry = unit(spec["radius"])
        p = flower(
            rx * W,
            ry * H,
            spec.get("tilt", 0),
            style["palette"]["rose"],
            spec.get("style_overrides", {}).get("mist_opacity", cfg["mist_opacity"]),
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
    p = Image.new(
        "RGBA", (max(t[0] for t in points) - u + 46, max(t[1] for t in points) - v + 46)
    )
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
                    *[
                        tuple(a[i] + (b[i] - a[i]) * t / n for i in (0, 1))
                        for t in (j, j + 0.57)
                    ],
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
                b,
                (b[0] - size * math.cos(t), b[1] - size * math.sin(t)),
                round(cfg["stroke"] * 2),
            )
    return p, u, v


def subtitle(s, txt, size, limit):
    def raster(line):
        return text(
            s,
            line,
            size,
            weight=s["type"]["subtitle_weight"],
            tone="text",
            outline=2,
            shadow=True,
        )

    tile = raster(txt)
    if tile.width <= limit:
        return tile
    from .meaning import legal_breaks

    midpoint = len(txt) / 2
    candidates = [
        i
        for i in legal_breaks(txt)
        if i < len(txt)
        and txt[i] not in "，。！？、；：）”"
        and txt[:i].strip()
        and txt[i:].strip()
    ]
    for i in sorted(
        candidates,
        key=lambda x: abs(x - midpoint) - (1 if txt[x - 1] in " ，、。！？" else 0),
    ):
        if abs(i - midpoint) > len(txt) * 0.22:
            continue
        items = [raster(line.strip()) for line in (txt[:i], txt[i:])]
        width = max(pic.width for pic in items)
        if width > limit:
            continue
        tile = Image.new("RGBA", (width, sum(pic.height for pic in items)))
        for j, pic in enumerate(items):
            tile.alpha_composite(pic, ((width - pic.width) // 2, j * items[0].height))
        return tile
    raise ValueError("Split this subtitle at a natural pause: " + txt)


class Layers:
    def __init__(self, project):
        self.p = project
        self.s = s = project.style
        self.events = []
        d = project.data
        typ = s["type"]
        W, H = project.canvas.size
        vertical = project.canvas.vertical
        for (a, b, txt), cue in zip(project.cues, d["cues"]):
            local = cue.get("style_overrides", {})
            size = (
                project.base_style["type"]["subtitle"] * local["subtitle_scale"]
                if "subtitle_scale" in local
                else typ["subtitle"]
            )
            size = round(size * (1.66 if vertical else 2))
            center = min(
                0.84 if vertical else 0.91,
                local.get("subtitle_y", typ["subtitle_cy"] * 2 / H),
            )
            tile = subtitle(s, txt, size, W - (360 if vertical else 210))
            self.add(
                a,
                b,
                tile,
                round((W - tile.width) / 2),
                round(center * H - tile.height / 2),
                "sub",
                0,
            )
        self.veil = np.asarray(shade(W, 740 if vertical else 480, "bottom"))
        hero = d.get("hero")
        if hero:
            end = hero["duration"]
            if vertical:
                pad = shade(W, 955, "bottom").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                label(
                    pad,
                    s,
                    126,
                    322,
                    d.get("author", "") + "   /   " + hero["kicker"],
                    68,
                    1800,
                    "serif",
                    530,
                    "accent",
                    shadow=True,
                )
                title = (
                    str(hero.get("number", ""))
                    + hero.get("unit", "")
                    + " "
                    + d["title"]
                ).strip()
                label(
                    pad,
                    s,
                    120,
                    545,
                    title,
                    min(144, 1740 // len(title)),
                    1800,
                    "serif",
                    550,
                    shadow=True,
                )
                ImageDraw.Draw(pad).line(
                    (130, 708, 321, 708), fill=s["palette"]["accent"], width=4
                )
                self.add(0, end, pad, 0, 0, "hero", 0.36)
            else:
                pad = shade(1760, 1940, "left")
                label(
                    pad,
                    s,
                    155,
                    650,
                    d["author"] + "   /   " + hero["kicker"],
                    76,
                    1460,
                    "serif",
                    540,
                )
                pen = ImageDraw.Draw(pad)
                if hero.get("number"):
                    label(
                        pad,
                        s,
                        132,
                        1080,
                        hero["number"],
                        642,
                        459,
                        "display",
                        440,
                        "accent",
                    )
                    label(pad, s, 625, 876, hero["unit"], 139, 400, "serif")
                    pen.line(
                        (1040, 875, 1480, 875), fill=s["palette"]["accent"], width=3
                    )
                    label(
                        pad,
                        s,
                        618,
                        1190,
                        d["title"],
                        typ["heading"] * 2,
                        1100,
                        "serif",
                        540,
                    )
                else:
                    label(
                        pad,
                        s,
                        145,
                        1000,
                        d["title"],
                        typ["heading"] * 2,
                        1520,
                        "serif",
                        540,
                    )
                self.add(0, end, pad, 0, 0, "hero", 0.36)
        for j, step in enumerate(d.get("steps", []), 1):
            start = step["at"]
            end = min(
                project.duration,
                start + step.get("duration", s["motion"]["chapter_seconds"]),
            )
            if j < len(d["steps"]):
                end = min(end, d["steps"][j]["at"])
            if vertical and hero:
                start = max(start, hero["duration"])
            if end - start < 1 / project.canvas.fps:
                continue
            pad = Image.new("RGBA", (1180, 195))
            label(
                pad,
                s,
                24,
                94,
                f"{j:02d}",
                94 if j < 100 else 63,
                159,
                "display",
                520,
                "accent",
                shadow=True,
            )
            ImageDraw.Draw(pad).line(
                (183, 95, 283, 95), fill=s["palette"]["accent"], width=3
            )
            label(
                pad,
                s,
                320,
                94,
                step["label"],
                typ["chapter"] * 2,
                829,
                weight=500,
                shadow=True,
            )
            self.add(
                start,
                end,
                pad,
                108 if vertical else 128,
                235 if vertical else 91,
                "chapter",
            )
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
                if vertical:
                    tile = tile.resize(
                        (round(tile.width * 0.82), round(tile.height * 0.82)),
                        Image.Resampling.LANCZOS,
                    )
                    X = min(X, W - 150 - tile.width)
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
                tile, X, Y = marker(s, spec, (W, H))
            tx, ty = unit(spec.get("end_point", [x, y]))
            path = None
            if spec.get("follow"):
                from .tracking import offsets

                path = offsets(project, spec)
            self.add(
                a,
                b,
                tile,
                X,
                Y,
                k,
                spec.get("fade"),
                (round((tx - x) * W), round((ty - y) * H)),
                path,
            )
        self.check()

    def add(self, a, b, tile, x, y, k, fade=None, delta=(0, 0), path=None):
        require(
            0 <= a < b <= self.p.duration and b - a >= 1 / self.p.canvas.fps - 0.001,
            "Invalid layer time: " + k,
        )
        if fade is None:
            fade = self.s["motion"]["fade"]
        require(fade >= 0, "Negative fade")
        self.events.append(
            (a, b, np.asarray(tile), x, y, k, min(fade, (b - a) / 2), *delta, path)
        )

    def check(self):
        W, H = self.p.canvas.size
        self.rects = []
        for a, b, tile, x, y, k, f, u, v, path in self.events:
            h, w = tile.shape[:2]
            l, t, r, bot = (
                min(x, x + u),
                min(y, y + v),
                max(x, x + u) + w,
                max(y, y + v) + h,
            )
            if path:
                shifts = [
                    (round(pt[0] * W), round(pt[1] * H))
                    for pt in path
                    if pt is not None
                ] or [(0, 0)]
                l = x + min(i for i, j in shifts)
                r = x + max(i for i, j in shifts) + w
                t = y + min(j for i, j in shifts)
                bot = y + max(j for i, j in shifts) + h
            require(
                l >= 0 and t >= 0 and r <= W and bot <= H,
                f"4K bound: {k} @ {a} [{l},{t},{r},{bot}]",
            )
            if k not in ("wash", "hero"):
                for prev in self.rects:
                    if (
                        prev["kind"] in ("wash", "hero")
                        or a >= prev["to"]
                        or prev["from"] >= b
                    ):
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
            rect = {"kind": k, "from": a, "to": b, "rect": [l, t, r, bot]}
            if path:
                rect.update(path=path, hidden=path.count(None))
            self.rects.append(rect)

    def reduced(self, start, end, divisor):
        from copy import copy

        out = copy(self)

        def reduce(tile):
            size = tuple(max(1, round(x / divisor)) for x in tile.shape[:2][::-1])
            return np.asarray(
                Image.fromarray(tile).resize(size, Image.Resampling.LANCZOS)
            )

        out.veil = reduce(self.veil)
        out.events = []
        for a, b, p, x, y, k, fade, u, v, path in self.events:
            if b <= start or a >= end:
                continue
            tile = reduce(p)
            w, h = self.p.canvas.size

            def axis(x, move, maxval):
                initial = min(maxval, round(x / divisor))
                return initial, min(maxval, round((x + move) / divisor)) - initial

            x, u = axis(x, u, w // divisor - tile.shape[1])
            y, v = axis(y, v, h // divisor - tile.shape[0])
            out.events.append((a, b, tile, x, y, k, fade, u, v, path))
        return out

    def apply(self, img, t, card=False):
        for a, b, p, x, y, k, fade, u, v, path in self.events:
            if (
                not a <= t < b
                or k == "sub"
                or (card and k in ("hero", "note", "wash", "chapter"))
            ):
                continue
            factor = smooth((t - a) / (b - a))
            alpha = smooth(min(t - a, b - t) / fade) if fade and not card else 1.0
            if k == "hero" and t < fade:
                alpha = 0.72 + 0.28 * alpha
            if path:
                fps = self.p.canvas.fps
                i = round(t * fps) - math.ceil(a * fps - 1e-6)
                if not 0 <= i < len(path) or path[i] is None:
                    continue
                u, v = path[i][0] * img.shape[1], path[i][1] * img.shape[0]
                factor = 1
            blend(img, p, x + round(factor * u), y + round(factor * v), alpha)
        if not card:
            for a, b, p, x, y, k, *_ in self.events:
                if k == "sub" and a <= t < b:
                    blend(img, self.veil, 0, img.shape[0] - len(self.veil))
                    blend(img, p, x, y)
                    break
        return img
