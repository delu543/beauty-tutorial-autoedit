"""Comparison plates use supplied points and source pixels, never invented swatches."""

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .art import flower, ground, label, shade, smooth
from .paths import ROOT, H, W, cmd, read, require
from .project import unit


def photo(p, item):
    path = p.source(item["src"])
    if "time" not in item:
        with Image.open(path) as f:
            return ImageOps.exif_transpose(f).convert("RGB")
    blob = cmd(
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-ss",
        item["time"],
        "-i",
        path,
        "-frames:v",
        1,
        "-vf",
        "format=rgb24",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-",
        capture=True,
    )
    import io

    return Image.open(io.BytesIO(blob)).convert("RGB")


def registration(wh, pair, zoom, size=(W // 2, H)):
    """2D rigid similarity. Equal scaling in both axes keeps the face shape intact."""
    W, H = 2 * size[0], size[1]
    pts = np.asarray([unit(q) for q in pair], dtype=float) * wh
    require(
        pts.shape == (2, 2) and pts[0, 0] < pts[1, 0] and 0.12 <= zoom <= 0.8,
        "Check left/right pupil order or zoom",
    )
    dst = np.asarray([[W * (1 - zoom) / 4, H * 0.46], [W * (1 + zoom) / 4, H * 0.46]])
    a, b = pts[1] - pts[0]
    require(a > 0.035 * wh[0] and abs(b / a) < 0.38, "Pupils too close or roll too large")
    m = (dst[1, 0] - dst[0, 0]) / (a * a + b * b) * np.array([[a, b], [-b, a]])
    mat = np.column_stack((m, dst[0] - m @ pts[0]))
    error = float(np.max(abs(pts @ m.T + mat[:, 2] - dst)))
    return mat, error


def comparison(p, b, report):
    require(len(b["items"]) == 2, "Two images needed for registration")
    items = b["items"]
    pics = [photo(p, c) for c in items]
    vertical = p.canvas.vertical
    W, H = (4320, 1210) if vertical else p.canvas.size
    layer = Image.new("RGBA", p.canvas.size)
    if vertical:
        for i, c in enumerate(items):
            label(
                layer, p.style, 132, 393 + 1460 * i, c["label"], 92, 1830, "serif", 555, shadow=True
            )
            ImageDraw.Draw(layer).line(
                (132, 491 + 1460 * i, 2028, 491 + 1460 * i),
                fill=p.style["palette"]["accent"],
                width=3,
            )
    else:
        layer.alpha_composite(shade(W, 515, "bottom").transpose(Image.Transpose.FLIP_TOP_BOTTOM))
        for i, c in enumerate(items):
            label(
                layer,
                p.style,
                W * (0.25 + 0.5 * i),
                204,
                c["label"],
                108,
                1760,
                "serif",
                555,
                center=True,
                shadow=True,
            )
        ImageDraw.Draw(layer).line(
            [(W // 2, 0), (W // 2, H)], fill=p.style["palette"]["accent"], width=4
        )

    def show(u):
        zoom = b["scale"] + (b.get("end_scale", b["scale"]) - b["scale"]) * smooth(
            (u - 0.38) / 0.36
        )
        o = ground_cached.copy()
        for i, (item, pic) in enumerate(zip(items, pics)):
            m, err = registration(pic.size, item["pupils"], zoom, (W // 2, H))
            # Optional independent check landmarks, e.g. outer corners.
            for check in item.get("check", []):
                source = np.asarray(unit(check[0])) * pic.size
                expected = np.asarray(unit(check[1])) * (W // 2, H)
                if u == 0:
                    err = max(err, float(np.linalg.norm(m[:, :2] @ source + m[:, 2] - expected)))
            require(
                err <= p.style["marks"]["align_max_px"],
                "Compare reference error exceeds tolerance",
            )
            if u in (0, 1):
                report.append(dict(side=i, zoom=zoom, px=err))
            rgb = cv2.warpAffine(
                arr[i],
                m,
                (W // 2, H),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=tuple(map(int, arr[i][0, 0])),
            )
            # Do not fabricate skin at the edge. Require real source coverage.
            inv = cv2.invertAffineTransform(m)
            xy = (
                np.array([[0, 0], [W // 2 - 1, 0], [0, H - 1], [W // 2 - 1, H - 1]]) @ inv[:, :2].T
                + inv[:, 2]
            )
            require(
                (xy >= -1).all() and (xy < np.array(pic.size) + 1).all(),
                "Comparison outside source. Increase scale or change frame.",
            )
            o.paste(Image.fromarray(rgb), (0, 505 + 1460 * i) if vertical else (i * (W // 2), 0))
        o.alpha_composite(layer)
        return np.array(o.convert("RGB"))

    ground_cached = ground(p.style, *p.canvas.size) if vertical else Image.new("RGBA", (W, H))
    arr = [np.asarray(im) for im in pics]
    return show


def swatches(out, p, b, report):
    table = photo(p, b)
    x, y, w, h = b["region"]
    require(
        x >= 0 and y >= 0 and min(w, h) > 0 and x + w <= 1.000001 and y + h <= 1.000001,
        "Bad table crop",
    )
    names = b["cells"]
    m = len(names)
    n = len(names[0])
    require(
        1 <= n <= 4 and 1 <= m <= 4 and all(len(row) == n for row in names),
        "Use a local grid up to 4 by 4",
    )
    cw, ch = (1720 - 42 * (n - 1)) // n, (1290 - 42 * (m - 1)) // m
    centers = {}
    for j, row in enumerate(names):
        for i, name in enumerate(row):
            # Only sample clean inner swatch pixels. Allow per-cell insets to avoid baked type.
            ix, iy, iw, ih = b.get("sample", [0.13, 0.12, 0.74, 0.42])
            require(
                min(ix, iy) >= 0 and min(iw, ih) > 0 and ix + iw <= 1 and iy + ih <= 1,
                "Invalid swatch inset",
            )
            left = table.width * (x + (i + ix) * w / n)
            top = table.height * (y + (j + iy) * h / m)
            crop = table.crop(
                (
                    round(left),
                    round(top),
                    round(left + table.width * iw * w / n),
                    round(top + table.height * ih * h / m),
                )
            )
            require(min(crop.size) > 1, "Insufficient swatch resolution")
            X, Y = (
                (220 if p.canvas.vertical else 1900) + i * (cw + 42),
                (1030 if p.canvas.vertical else 378) + j * (ch + 42),
            )
            tile = ImageOps.fit(crop, (cw, ch), Image.Resampling.LANCZOS)
            out.paste(tile, (X, Y))
            ink = "ink" if tile.convert("L").resize((1, 1)).getpixel((0, 0)) >= 135 else "text"
            label(
                out,
                p.style,
                X + cw / 2,
                Y + ch / 2,
                str(name),
                min(137, ch // 3),
                cw * 0.62,
                "numeral",
                510,
                ink,
                True,
            )
            centers[j, i] = (X + cw // 2, Y + ch // 2)
    pen = ImageDraw.Draw(out)
    last = None
    for j, i in b.get("path", []):
        center = centers[j, i]
        u, v = center
        pen.rectangle(
            (u - cw // 2 - 9, v - ch // 2 - 9, u + cw // 2 + 9, v + ch // 2 + 9),
            outline=p.style["palette"]["accent"],
            width=7,
        )
        if last:
            a, r = last
            require(abs(a - j) + abs(r - i) == 1, "Steps must be adjacent")
            dx, dy = i - r, j - a
            ox, oy = centers[last]
            cx, cy = (ox + u) // 2, (oy + v) // 2
            size = min(cw, ch) * 0.16
            pt = lambda t, l: (cx + size * (t * dx - l * dy), cy + size * (t * dy + l * dx))
            pen.line([pt(-1, 0), pt(1, 0)], fill="#643D34", width=8)
            pen.line([pt(0.58, -0.26), pt(1, 0), pt(0.58, 0.26)], fill="#643D34", width=8)
        last = (j, i)
    label(out, p.style, 175, 693 if p.canvas.vertical else 717, b["label"], 145, 1580, "serif", 530)
    for i, line in enumerate(b["note"].split("\n")):
        require(i < (2 if p.canvas.vertical else 4), "Split the swatch note")
        label(
            out,
            p.style,
            175,
            (2500 if p.canvas.vertical else 1000) + 160 * i,
            line,
            85,
            1620,
            tone="accent",
        )
    report.append(dict(cells=m * n, path=b.get("path", []), centers=list(centers.values())))


def portraits(out, p, b):
    items = b["items"]
    count = len(items)
    require(1 <= count <= 4, "Use up to four panels")
    s = p.style
    pen = ImageDraw.Draw(out)
    if p.canvas.vertical:
        label(out, s, 1080, 410, b["label"], 118, 1890, "serif", 520, center=True)
        pen.line((148, 569, 2012, 569), fill=s["palette"]["muted"], width=2)
        cols = 2 if count >= 3 else 1
        for i, c in enumerate(items):
            cx = (i % cols + 0.5) * (1960 // cols) + 100
            top = 662 + 1070 * (i // cols) + (405 if count == 1 else 0)
            if b["kind"] == "gallery":
                tile = ImageOps.contain(
                    photo(p, c), (1960 // cols - 66, 816), Image.Resampling.LANCZOS
                )
                out.paste(tile, (round(cx - tile.width / 2), top + 410 - tile.height // 2))
            else:
                face(out, s, cx, top, 2.12, c["marks"])
            label(
                out, s, cx, top + 919, c["label"], 80, 1960 // cols - 40, "serif", 500, center=True
            )
        return
    label(out, s, W / 2, 209, b["label"], 138, W - 400, "serif", 520, center=True)
    pen.line((188, 366, W - 188, 366), fill=s["palette"]["muted"], width=2)
    cell = (W - 300) // count
    for i, c in enumerate(items):
        cx = 150 + cell * (i + 0.5)
        if i:
            pen.line((cx - cell / 2, 533, cx - cell / 2, 1638), fill="#76625D", width=2)
        label(out, s, cx, 1644, c["label"], 98, cell - 21, "serif", 500, center=True)
        if b["kind"] == "gallery":
            tile = ImageOps.contain(photo(p, c), (cell - 46, 996), Image.Resampling.LANCZOS)
            out.paste(tile, (int(cx - tile.width / 2), 1000 - tile.height // 2))
            continue
        face(out, s, cx, 390, min((cell - 18) / 340, 2.87), c["marks"])


def face(out, s, cx, top, scale, marks):
    pen = ImageDraw.Draw(out)
    diagram = read(ROOT / "assets/diagram.json")
    w, h = diagram["size"]
    place = lambda x, y: (round(cx + (x - w / 2) * scale), round(top + y * scale))
    t = np.linspace(0, 1, 35)[:, None]
    for path in diagram["paths"]:
        for side in (1, -1):
            xy = np.array(path["curve"])
            xy[:, 0] = w / 2 + side * (xy[:, 0] - w / 2)
            for k in range(0, len(xy) - 3, 3):
                a, f, g, z = xy[k : k + 4]
                curve = (
                    (1 - t) ** 3 * a + 3 * t * (1 - t) ** 2 * f + 3 * t * t * (1 - t) * g + t**3 * z
                )
                pen.line(
                    [place(*v) for v in curve],
                    fill=s["palette"]["ivory"],
                    width=round(path["width"] * scale),
                )
    for mark in marks:
        x, y = unit(mark)
        u, v = place(x * w, 60 + y * 300)
        for size, color in [(1.55, "#E2A97E"), (1, "#FFDFB1"), (0.62, "#FFF0D7")]:
            spot = flower(58 * size * scale / 2.87, 38 * size * scale / 2.87, 0, color, 0.61)
            out.alpha_composite(spot, (u - spot.width // 2, v - spot.height // 2))


def board(p, slug, report):
    b = p.data["boards"][slug]
    kind = b["kind"]
    if kind == "compare":
        return comparison(p, b, report)
    if kind == "freeze":
        o = ImageOps.fit(photo(p, b), p.canvas.size, Image.Resampling.LANCZOS).convert("RGBA")
    else:
        o = ground(p.style, *p.canvas.size)
        if kind == "swatches":
            swatches(o, p, b, report)
        elif kind in ("diagram", "gallery"):
            portraits(o, p, b)
        else:
            raise ValueError("Unknown board type: " + kind)
    arr = np.asarray(o.convert("RGB"))
    return lambda u: arr.copy()
