"""Offline, client-local HTML with only its own media and subset fonts."""

import base64
import html
import io
import json
import logging
import re
from zipfile import ZIP_STORED, ZipFile

from fontTools import subset
from fontTools.ttLib import TTFont

from .paths import HOME, ROOT, cmd, require, sha


def dataurl(p):
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()


def fonts(document):
    # Keep OFL copyright and full license with embedded subsets.
    pieces = []
    logging.getLogger("fontTools.subset").setLevel(logging.ERROR)
    chars = "".join(sorted(set(re.sub(r"data:[^,]+;base64,[a-zA-Z0-9+/=]+", "", document))))
    for name, role in [("LocalSans", "sans"), ("LocalSerif", "serif")]:
        font = TTFont(str(HOME / "fonts" / (role + ".ttf")))
        opts = subset.Options()
        opts.name_IDs = ["*"]
        slim = subset.Subsetter(options=opts)
        slim.populate(text=chars + "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
        slim.subset(font)
        buf = io.BytesIO()
        font.save(buf)
        font.close()
        b64 = base64.b64encode(buf.getvalue()).decode()
        lic = (ROOT / "licenses" / (role + "-OFL.txt")).read_text(encoding="utf-8")
        pieces.append(
            "/* "
            + lic
            + " */\n@font-face{font-family:"
            + name
            + ";font-weight:200 900;src:url(data:font/ttf;base64,"
            + b64
            + ') format("truetype")}'
        )
    return "\n".join(pieces)


def encode(data):
    return (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def page(p, run):
    d = p.data
    chapters = [[x["start"], x["end"], x["label"], x.get("card")] for x in d["chapters"]]
    guides = {
        i: [dataurl(run / "work" / f"guide-{i}.jpg"), *c["guide"]]
        for i, c in enumerate(d["chapters"])
        if not c.get("card")
    }
    colors = p.style["palette"]
    require(re.fullmatch("#[0-9a-fA-F]{6}", colors["accent"]), "Bad CSS color")
    data = dict(
        TITLE=html.escape(d["title"]),
        AUTHOR=html.escape(d["author"]),
        COUNT=str(len(chapters)),
        ASPECT="9/16" if p.canvas.vertical else "16/9",
        ORIENTATION="portrait" if p.canvas.vertical else "landscape",
        VIDEO="film-1080p.mp4",
        POSTER=dataurl(run / "work/poster.jpg"),
        ACCENT=colors["accent"],
        CARDS=encode([f"mobile/{i + 1:02d}.jpg" for i in range(len(d["cards"]))]),
        BONUS=encode(guides),
        PARTS=encode(chapters),
    )
    src = (ROOT / "assets/practice.html").read_text(encoding="utf8")
    data["FONT"] = fonts(src + str(data))
    page = re.sub("@@([A-Z]+)@@", lambda m: data[m[1]], src)
    (run / "delivery/index.html").write_text(page, encoding="utf8")


def test_page(p, run, qc_folder):
    cmd(
        "node",
        ROOT / "scripts/test-viewer.cjs",
        run,
        str(p.duration),
        len(p.data["chapters"]),
        len(p.data["cards"]),
        qc_folder,
        *p.canvas.at(1920),
    )


def archive(dest, files, base):
    with ZipFile(dest, "x", compression=ZIP_STORED) as z:
        for f in files:
            require(f.is_file() and not f.is_symlink(), "Missing/linked package file")
            z.write(f, "practice/" + str(f.relative_to(base)))
    verify_zip(dest, files, base)


def verify_zip(dest, files, base):
    import hashlib

    with ZipFile(dest) as z:
        require(
            z.namelist() == ["practice/" + str(f.relative_to(base)) for f in files]
            and z.testzip() is None,
            "Unexpected archive members",
        )
        for path, f in zip(z.namelist(), files):
            with z.open(path) as reader:
                require(
                    hashlib.file_digest(reader, "sha256").hexdigest() == sha(f),
                    "Content mismatch: " + f.name,
                )


def packages(p, run, verify=False):
    dest = run / "delivery"
    files = lambda size: [dest / size / f"{i + 1:02d}.jpg" for i in range(len(p.data["cards"]))]
    op = verify_zip if verify else archive
    for size in ["mobile", "landscape"] if p.cards else []:
        op(dest / (size + ".zip"), files(size), dest)
    if not p.practice:
        return
    op(
        dest / "practice.zip",
        [dest / "index.html", dest / "film-1080p.mp4", *files("mobile")],
        dest,
    )
