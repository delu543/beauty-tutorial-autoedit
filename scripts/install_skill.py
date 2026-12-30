#!/usr/bin/env python3
"""Link this checkout or copy only the verified distribution. Never replace another entry."""

import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "beauty-tutorial-autoedit"


def install(base, copy=False):
    dst = Path(base).expanduser().resolve() / NAME
    if dst.is_symlink() and dst.resolve() == ROOT:
        print("Already linked:", dst)
        return dst
    if dst.exists() or dst.is_symlink():
        raise FileExistsError("Existing skill left unchanged: " + str(dst))
    if ROOT in dst.parents or dst == ROOT:
        raise ValueError("Choose a skills folder outside this checkout")
    files = json.loads((ROOT / "release.json").read_text(encoding="utf8"))["files"]
    for name, expected in files.items():
        p = ROOT / name
        if (
            ROOT not in p.resolve().parents
            or p.is_symlink()
            or hashlib.sha256(p.read_bytes()).hexdigest() != expected
        ):
            raise ValueError("Release mismatch: " + name)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if copy:
        dst.mkdir()
        for name in [*files, "release.json"]:
            (dst / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, dst / name)
    else:
        dst.symlink_to(ROOT, target_is_directory=True)
    print("Installed:", dst)
    return dst


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("agent", choices=["codex", "claude", "other"])
    parser.add_argument("--skills-dir", type=Path)
    parser.add_argument("--copy", action="store_true")
    args = parser.parse_args()
    base = args.skills_dir
    if not base:
        if args.agent == "other":
            parser.error("--skills-dir is required")
        key = "CODEX_HOME" if args.agent == "codex" else "CLAUDE_CONFIG_DIR"
        base = Path(os.environ.get(key) or Path.home() / ("." + args.agent)) / "skills"
    install(base, args.copy)
