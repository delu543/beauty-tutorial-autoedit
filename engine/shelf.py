"""Opt-in, revocable pointers to local reference excerpts. Never import them into a cut."""

from pathlib import Path
import re

from .atlas import cases
from .paths import external, probe, read, require, sha
from .preferences import atomic, home, locked


def load():
    f = home() / "references.json"
    require(not f.is_symlink(), "Do not link a personal library")
    return read(f) if f.exists() else {}


def list_cases():
    return {
        k: {f: v[f] for f in ("case", "why", "start", "stop")}
        for k, v in load().items()
    }


def save(identifier, src, start, stop, case, why, confirmed):
    require(confirmed, "请先确认是否允许以后在本机对看此段")
    require(
        re.fullmatch("[a-zA-Z0-9_-]{1,48}", identifier) and case in cases(),
        "检查参照编号和主题",
    )
    p = Path(src).expanduser()
    require(
        p.is_absolute() and p.is_file() and not p.is_symlink(),
        "请指定本机可读成片绝对路径",
    )
    p = external(p)
    require(len(why.strip()) >= 5 and len(why) <= 240, "写明本例值得学的具体判断")
    require(
        p.suffix.lower() in (".mp4", ".m4v", ".mov", ".webm", ".mkv"), "只登记本地视频"
    )
    meta = probe(p)
    video = next(
        (
            t
            for t in meta["streams"]
            if t["codec_type"] == "video"
            and not t.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    require(
        video
        and 0
        <= start
        < stop
        <= float(video.get("duration") or meta["format"]["duration"]) + 0.001,
        "请检查参照片段范围",
    )
    record = dict(
        path=str(p), digest=sha(p), start=start, stop=stop, case=case, why=why
    )
    with locked(home()):
        records = load()
        require(identifier not in records, "编号已存在，请另用编号或明确撤销旧授权")
        records[identifier] = record
        atomic(home() / "references.json", records)


def locate(identifier):
    record = load().get(identifier)
    require(record, "未登记或授权已撤回")
    p = Path(record["path"])
    require(
        p.is_absolute()
        and p.is_file()
        and p.resolve() == p
        and sha(p) == record["digest"],
        "参照片已移动或内容不一致，不沿用授权",
    )
    return record


def revoke(identifier, confirmed):
    require(confirmed, "需本人明确撤回")
    with locked(home()):
        records = load()
        require(identifier in records, "未登记该片段")
        del records[identifier]
        atomic(home() / "references.json", records)
