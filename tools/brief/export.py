"""Render an offline form, a shareable poster and a verified text download."""

import base64
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.paths import cmd, external, read, require
from engine.practice import fonts

BASE = Path(__file__).parent


def art(index):
    parts = [
        '<path d="M21 37L100 8L108 21L32 50Z" fill="#977258"/><path d="M31 29Q1 31 3 63Q46 75 47 39" fill="#795047"/>',
        '<path d="M31 67H88" stroke="#87614f" stroke-width="3"/>',
        '<circle cx="90" cy="43" r="6" fill="none" stroke="#966744" stroke-width="2"/>',
        '<path d="M82 48L107 31M94 31H107V44" fill="none" stroke="#966744" stroke-width="2"/>',
    ]
    eyes = '<path d="M15 45Q50 9 95 43Q47 67 15 45" fill="none" stroke="#5E4133" stroke-width="2"/><circle cx="51" cy="39" r="9" fill="#604635"/>'
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 116 88">'
        + (eyes if index else "")
        + parts[index]
        + "</svg>"
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def export(folder, questions=None):
    folder = external(folder)
    cfg = read(questions or BASE / "questions.json")
    require([len(q["choices"]) for q in cfg] == [0, 0, 4, 3, 3, 0], "Keep the six response types")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    parts = {"BRUSH": art(0)}
    for i, item in enumerate(cfg, 1):
        parts[f"TITLE{i}"] = html.escape(item["title"])
        body = ""
        for j, name in enumerate(item["choices"]):
            choice = chr(65 + j)
            caption = html.escape(name, quote=True)
            thumb = f'<img alt="" width="116" height="88" src="{art(j + 1)}">' if i == 4 else ""
            body += (
                f'<label class="choice"><input name="q{i}" type="radio" value="{choice}" data-caption="{caption}">'
                f'<span class="tile">{thumb}<span class="opt"><b>{choice}</b><span>{caption}</span></span></label>'
            )
        parts[f"OPTIONS{i}"] = body
    source = (BASE / "page.html").read_text(encoding="utf8")
    parts["FONT"] = fonts(source + str(cfg))
    page = re.sub("@@([A-Z0-9]+)@@", lambda m: parts[m[1]], source)
    (folder / "brief.html").write_text(page, encoding="utf8")
    cmd("node", BASE / "export.cjs", folder)
    return folder


if __name__ == "__main__":
    export(*sys.argv[1:])
