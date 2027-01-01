"""Import only selected attachments. Keep provenance private and the originals independent."""

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path

from engine.paths import HOME, ROOT, dump, external, probe, read, require, sha
from scripts.new_project import create

from .canvas import suggest
from .color import classify
from .space import check as disk_check
from .stills import convert

KINDS = {
    "video": "mp4 mov m4v mkv webm avi mts m2ts mxf",
    "audio": "wav aif aiff mp3 flac m4a aac ogg opus caf",
    "image": "jpg jpeg png heic heif webp tif tiff bmp avif",
    "note": "srt vtt txt md pdf docx rtf ass",
}
FORMATS = {"." + ext: role for role, keys in KINDS.items() for ext in keys.split()}


def hint(name, kind):
    parts = Path(name.casefold()).parts
    for part in reversed(parts):
        raw = any(x in part for x in ("原素材", "原片", "原始", "原视频", "素材", "raw", "footage"))
        ref = any(x in part for x in ("对标", "参考", "成片", "已发布", "reference", "final"))
        if part != parts[-1] and raw and ref:
            continue
        if ref:
            return "参考候选"
        if kind == "video" and raw:
            return "原片候选"
        if kind == "image" and any(k in part for k in ("封面", "cover")):
            return "封面候选"
    name = name.casefold()
    if kind == "audio":
        if any(x in name for x in ("音乐", "配乐", "bgm", "music")):
            return "配乐候选，授权待核对"
        return "声音待听辨"
    if kind == "image":
        return "封面候选" if any(x in name for x in ("封面", "cover")) else "图片或旁注"
    return "原片候选" if kind == "video" else "文字或说明"


def candidates(paths, dest):
    ignored = []
    sources = []

    def add(p, display):
        if p.is_symlink() or not p.is_file() or p.suffix.lower() not in FORMATS:
            ignored.append(display)
        else:
            sources.append((p, display))

    for spec in paths:
        p = Path(spec).expanduser()
        require(not p.is_symlink(), "Pass the actual attachment, not a link")
        p = p.resolve(strict=True)
        if p.is_file():
            add(p, p.name)
            continue
        require(
            p.is_dir()
            and p not in (Path(p.anchor), Path.home())
            and all(
                p != q and p not in q.parents and q not in p.parents for q in (dest, ROOT, HOME)
            ),
            "Select only the actual source folder, outside the installation and destination",
        )
        for root, folders, files in os.walk(p, followlinks=False):
            folder = Path(root)
            if (folder / "project.json").is_file() and (folder / "runs").is_dir():
                ignored.append(folder.name + "/")
                folders[:] = []
                continue
            folders[:] = sorted(
                n
                for n in folders
                if not n.startswith(".")
                and n not in ("node_modules", "__pycache__")
                and not (folder / n).is_symlink()
            )
            for name in sorted(files):
                if not name.startswith("."):
                    f = folder / name
                    add(f, str(f.relative_to(p.parent)))
    require(sources, "No readable supported attachments. Pass actual files or their folder.")
    return sources, ignored


def independent_copy(src, dst):
    require(not dst.exists(), "Destination exists")
    # Native copy-on-write where available. Never hard-link to an attachment.
    if platform.system() == "Darwin" and Path("/bin/cp").exists():
        result = subprocess.run(["/bin/cp", "-c", src, dst], capture_output=True)
        if result.returncode == 0:
            dst.chmod(0o600)
            return
    shutil.copyfile(src, dst)
    dst.chmod(0o600)


def ingest(directory, paths):
    project = external(directory)
    require(not project.exists(), "Existing project. Use resume or choose a new location.")
    sources, ignored = candidates(paths, project)
    index = {}
    items = []
    aliases = []
    for src, display in sources:
        digest = sha(src)
        if digest in index:
            aliases.append(
                {
                    "name": display,
                    "role_hint": hint(display, FORMATS[src.suffix.lower()]),
                    "same_as": index[digest],
                }
            )
            continue
        kind = FORMATS[src.suffix.lower()]
        label = f"{kind}{len(items) + 1:03d}"
        index[digest] = label
        info = dict(
            id=label,
            kind=kind,
            original=display,
            role_hint=hint(display, kind),
            file=label + src.suffix.lower(),
            sha256=digest,
            bytes=src.stat().st_size,
        )
        items.append((src, info))
    budget = disk_check(project, sum(i["bytes"] for _, i in items), "素材导入")
    create(project)
    config = read(project / "project.json")
    for src, i in items:
        target = project / "inputs" / i["file"]
        independent_copy(src, target)
        require(
            sha(target) == i["sha256"],
            "File changed during import. Keep original and retry in a new project.",
        )
        if i["kind"] == "note":
            continue
        try:
            if target.suffix.lower() in (".heic", ".heif"):
                dest = target.with_suffix(".png")
                i["conversion"] = convert(target, dest)
                target = dest
            media = probe(target)
            i["tracks"] = [
                {
                    k: t[k]
                    for k in (
                        "codec_type",
                        "codec_name",
                        "width",
                        "height",
                        "avg_frame_rate",
                        "color_transfer",
                        "sample_rate",
                        "duration",
                        "channels",
                    )
                    if k in t
                }
                for t in media["streams"]
            ]
            vt = next(
                (
                    s
                    for s in media["streams"]
                    if s.get("codec_type") == "video"
                    and not s.get("disposition", {}).get("attached_pic")
                ),
                None,
            )
            if i["kind"] == "video" and vt and "width" in vt:
                i["canvas"] = suggest(vt)
                try:
                    i["transfer"] = classify(vt)
                except ValueError:
                    i["transfer"] = "needs-review"
            i["seconds"] = media.get("format", {}).get("duration")
            require(
                any(t.get("codec_type") in ("audio", "video") for t in i["tracks"]),
                "No usable streams",
            )
        except (subprocess.CalledProcessError, KeyError, ValueError, OSError, RuntimeError):
            i["warning"] = "无法直接解码，查看原件并决定如何处理"
            continue
        config["media"][i["id"]] = target.name
    primary = max(
        (
            i
            for _, i in items
            if i.get("canvas") and i["id"] in config["media"] and "参考" not in i["role_hint"]
        ),
        key=lambda i: (
            float(i.get("seconds") or 0)
            if str(i.get("seconds")).replace(".", "", 1).isdigit()
            else 0
        ),
        default=None,
    )
    if primary:
        config.update({k: primary["canvas"][k] for k in ("fps", "aspect")})
    dump(project / "project.json", config)
    cameras = [
        i
        for _, i in items
        if i.get("canvas") and i["id"] in config["media"] and "参考" not in i["role_hint"]
    ]
    report = {
        "files": [i for _, i in items],
        "duplicates": aliases,
        "skipped": ignored,
        "disk": budget,
        "primary": primary["id"] if primary else None,
        "confirm_camera": not cameras
        or len({(i["canvas"]["aspect"], i["canvas"]["fps"]) for i in cameras}) > 1,
    }
    dump(project / "notes/intake.json", report)
    print(
        json.dumps(
            dict(
                project=str(project),
                skill=str(ROOT / "SKILL.md"),
                inventory=str(project / "notes/intake.json"),
                files=len(items),
                duplicates=len(aliases),
                skipped=len(ignored),
                unreadable=sum("warning" in i for _, i in items),
            ),
            ensure_ascii=False,
        )
    )
