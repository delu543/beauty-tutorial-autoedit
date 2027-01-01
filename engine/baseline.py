"""Detect accidental distribution changes, even in a copy without Git."""

from . import __version__
from .paths import ROOT, read, require, sha


def verify():
    import yaml

    meta = read(ROOT / "release.json")
    require(
        meta["version"] == __version__ == read(ROOT / "package.json")["version"],
        "Version drift",
    )
    for name, value in meta["files"].items():
        file = ROOT / name
        require(
            file.is_file()
            and ROOT in file.resolve().parents
            and not file.is_symlink()
            and sha(file) == value,
            "Changed distribution file: " + name,
        )
    s = (ROOT / "SKILL.md").read_text(encoding="utf8")
    front = yaml.safe_load(s.split("---", 2)[1])
    require(
        front["name"] == read(ROOT / "package.json")["name"] and front["description"],
        "Skill metadata",
    )
    require(
        __version__ in (ROOT / "CHANGELOG.md").read_text(encoding="utf8"),
        "Missing release notes",
    )
    spec = read(ROOT / "tests/golden.json")
    default = ROOT / "profiles" / spec["profile"] / "style.json"
    require(sha(default) == spec["style_sha256"], "Golden style changed")
    require(
        sha(ROOT / "assets/diagram.json") == spec["linework_sha256"],
        "Golden diagram changed",
    )
    require(
        (ROOT / "references/regression-guard.md").is_file(), "Missing manual review"
    )
    from .atlas import cases
    from .meaning import differences
    from .editorial import template

    catalog = cases()
    require(
        set(catalog)
        >= {
            "presence",
            "jaw",
            "silence",
            "mist",
            "reveal",
            "load",
            "condition",
            "lesson",
            "close",
        }
        and all(
            0 < r["key"] < 5 and r["check"] and r["exception"] for r in catalog.values()
        ),
        "Incomplete decision examples",
    )
    require(
        differences("偏冷", "偏暖")
        and differences("一滴", "两滴")
        and template({"items": []}, "")["schema"] == 2,
        "Editorial contract failed",
    )
    require(
        (ROOT / "references/director-review.md").is_file(), "Missing director review"
    )
    return (
        "v"
        + __version__
        + " | "
        + str(len(meta["files"]))
        + " distribution files, style, study library and director review"
    )
