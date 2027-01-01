#!/usr/bin/env python3
"""Create a client-local project without copying any customer material."""

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import preferences
from engine.paths import ROOT, dump, external, read, require, sha, within


def create(destination, name="calm-editorial-beauty", example=False):
    dest = external(destination)
    profile = within(ROOT / "profiles", name)
    require(profile.parent == ROOT / "profiles" and profile.is_dir(), "Unknown profile")
    config = read(ROOT / "assets/episode.example.json")
    style = read(profile / "style.json")
    require(style["id"] == name, "Style ID must match directory")
    if not example:
        config = {k: config[k] for k in ["schema", "fps"]}
        config.update(
            title="",
            author="",
            media={},
            boards={},
            shots=[],
            actions=[],
            voice=[],
            cues=[],
            music=[],
            layers=[],
            cards=[],
            chapters=[],
        )
    config.update(kind="tutorial", aspect="16:9", style_overrides={})
    pref = {} if example else preferences.load()
    location = preferences.home()
    require(
        dest != location and location not in dest.parents and dest not in location.parents,
        "Choose an edit folder separate from the creator settings",
    )
    config["profile"] = dict(id=name, version=style["version"], sha256=sha(profile / "style.json"))
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for child in ("inputs", "notes", "runs", "profile"):
        (dest / child).mkdir(mode=0o700)
    for f in ("style.json", "PROFILE.md"):
        shutil.copyfile(profile / f, dest / "profile" / f)
    dump(dest / "project.json", config)
    dump(dest / "profile/preferences.json", pref)
    release = ROOT / "release.json"
    dump(
        dest / "engine-lock.json",
        {
            "version": read(release)["version"],
            "manifest": sha(release),
            "profile": config["profile"]["sha256"],
            "preferences": sha(dest / "profile/preferences.json"),
        },
    )
    print("Created:", dest)
    return dest


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("--profile", default="calm-editorial-beauty")
    p.add_argument("--example", action="store_true")
    a = p.parse_args(args)
    create(a.project, a.profile, a.example)


if __name__ == "__main__":
    main()
