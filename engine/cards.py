"""Two real layouts. The annotations come from the final compositing pipeline."""

from PIL import Image, ImageDraw, ImageOps

from .art import ground, label
from .paths import H, W, require, stamp
from .project import unit


def wrap_note(line, columns=10):
    """Balance short Chinese lines. Keep closing punctuation with the previous word."""
    parts = []
    while len(line) > columns:
        rows = (len(line) + columns - 1) // columns
        cut = round(len(line) / rows)
        while cut > 1 and line[cut] in "。，、！：；？）”」』":
            cut -= 1
        parts.append(line[:cut])
        line = line[cut:]
    return [*parts, line]


def draw(p, run, i, info, mobile):
    s = p.style
    title = info["title"]
    rows = info["rows"]
    with Image.open(run / "work" / f"card-{i}.png") as f:
        img = f.convert("RGB")
    if info.get("crop"):
        x, y, w, h = info["crop"]
        require(
            min(w, h) > 0 and x >= 0 and y >= 0 and x + w <= 1 and y + h <= 1,
            "Card crop exceeds frame",
        )
        img = img.crop(
            (
                round(x * img.width),
                round(y * img.height),
                round((x + w) * img.width),
                round((y + h) * img.height),
            )
        )
    w, h = (1800, 2400) if mobile else (W, H)
    board = ground(s, w, h)
    draw = ImageDraw.Draw(board)

    def rule(a, b, v):
        draw.line((a, v, b, v), fill="#846E66", width=2)

    m = next(m for m in p.shots if m["at"] <= info["at"] < m["end"])
    layout = p.data["boards"].get(m.get("board"), {})
    if mobile:
        label(
            board, s, 104, 107, p.data["author"] + "    /    " + p.data["title"], 54, 1210, "serif"
        )
        label(board, s, 1374, 107, "跟 练 笔 记", 54, 375, tone="accent")
        rule(105, 1694, 192)
        label(board, s, 98, 320, title, 109, 1600, "serif", 555)
        kind = layout.get("kind") if "crop" not in info else None
        if kind == "swatches":
            img = img.crop((180, 990, 1982, 2357) if p.canvas.vertical else (1860, 340, 3662, 1707))
        if p.canvas.vertical and kind == "compare":
            # Reflow exact registered panels, without the video's title and subtitle gutters.
            for j, item in enumerate(layout["items"]):
                top = 505 + 1460 * j
                panel = img.crop((0, top, 2160, top + 1210))
                panel.thumbnail((916, 512), Image.Resampling.LANCZOS)
                y = 435 + j * 548
                board.paste(panel, (758, y))
                label(board, s, 106, y + 155, f"{j + 1:02}", 66, 445, "numeral", 500, "accent")
                label(
                    board,
                    s,
                    106,
                    y + 285,
                    item["label"],
                    min(82, 594 // max(len(item["label"]), 1)),
                    620,
                    "serif",
                    530,
                )
                rule(108, 664, y + 398)
        elif p.canvas.vertical and not kind and "crop" not in info:
            # Preserve the full-height gesture, with notes alongside the frame.
            photo = ImageOps.contain(img, (913, 1640), Image.Resampling.LANCZOS)
            board.paste(photo, (100, 475))
            step = 1590 / len(rows)
            for j, (k, v) in enumerate(rows):
                y = 500 + j * step
                rule(1088, 1690, y)
                label(board, s, 1088, y + 85, k, 61, 589, tone="accent")
                require(0 < len(v) <= 24, "Split a dense mobile note")
                chunks = wrap_note(v)
                for index, line in enumerate(chunks):
                    label(board, s, 1088, y + 187 + index * 77, line, 56, 602, weight=445)
            rows = []
        elif kind == "diagram" and len(layout["items"]) == 4:
            for j, it in enumerate(layout["items"]):
                from .boards import face

                u, v = 483 + 825 * (j % 2), 398 + 853 * (j // 2)
                face(board, s, u, v, 1.77, it["marks"])
                label(board, s, u, v + 746, it["label"], 69, 770, "serif", 525, center=True)
            draw.line((900, 475, 900, 2035), fill="#846E66", width=2)
            rule(108, 1692, 1215)
            label(board, s, 900, 2135, rows[0][-1], 62, 1620, center=True, tone="accent")
            require(len(rows) == 1, "Keep one caption with the 2 by 2 plate")
            rows = []
        else:
            photo = ImageOps.contain(img, (1800, 1012), Image.Resampling.LANCZOS)
            board.paste(photo, ((w - photo.width) // 2, 465 + (1012 - photo.height) // 2))
        step = 622 / max(1, len(rows))
        for j, (k, v) in enumerate(rows):
            y = 1530 + step * (j + 0.5)
            if j:
                rule(105, 1694, y - step / 2)
            label(board, s, 108, y, k, 64, 320, tone="accent")
            label(board, s, 450, y, v, min(66, 1225 // max(1, len(v))), 1260, weight=445)
            require(len(v) <= 24, "Split a dense mobile note")
        rule(105, 1694, 2212)
        y = 2302
    else:
        # Preserve comparison geometry; choose a portrait crop only on an explicit focal instruction.
        half = "focus" in info
        if p.canvas.vertical and layout.get("kind") == "compare" and not info.get("crop"):
            for j, item in enumerate(layout["items"]):
                top = 505 + 1460 * j
                panel = img.crop((0, top, 2160, top + 1210))
                panel.thumbnail((1550, 867), Image.Resampling.LANCZOS)
                board.paste(panel, (112, 82 + j * 949))
                label(
                    board,
                    s,
                    1710,
                    492 + j * 949,
                    item["label"],
                    min(86, 600 // len(item["label"])),
                    644,
                    "serif",
                    530,
                )
            x, span = 2440, 1260
        elif half:
            pic = ImageOps.fit(
                img, (1800, 1940), Image.Resampling.LANCZOS, centering=tuple(unit(info["focus"]))
            )
            board.paste(pic, (0, 0))
            x = 1940
            span = 1740
        else:
            pic = ImageOps.contain(img, (2330, 1720), Image.Resampling.LANCZOS)
            board.paste(pic, ((2360 - pic.width) // 2, (1930 - pic.height) // 2))
            x = 2460
            span = 1240
        label(board, s, x, 202, "跟 练 笔 记", 65, span, "sans", 480, "accent")
        label(board, s, x, 431, title, min(134, (span - 10) // len(title)), span, "serif", 545)
        step = 1180 / len(rows)
        for j, (k, v) in enumerate(rows):
            y = 660 + j * step
            rule(x, x + span, y)
            label(board, s, x, y + 78, k, 71, span, "sans", 530, "accent")
            label(board, s, x, y + 201, v, min(77, (span - 10) // max(1, len(v))), span)
        rule(114, w - 105, 1948)
        y = 2050
    label(
        board,
        s,
        105,
        y,
        ("回看   " if mobile else p.data["author"] + "   /   " + p.data["title"] + "       ")
        + stamp(info["at"]),
        58 if mobile else 66,
        w - 720,
    )
    label(
        board,
        s,
        w - 300,
        y,
        f"{i:02d}    /    {len(p.data['cards']):02d}",
        64,
        462,
        "numeral",
        470,
        "accent",
        True,
    )
    return board.convert("RGB")


def create(p, run):
    for size in ("landscape", "mobile"):
        dest = run / "delivery" / size
        dest.mkdir()
        for i, n in enumerate(p.data["cards"], 1):
            card = draw(p, run, i, n, size == "mobile")
            card.save(dest / f"{i:02d}.jpg", quality=96, subsampling=0)
            card.thumbnail((390, 520))
            card.save(run / "qc" / f"{size}-{i:02d}.jpg", quality=94)
