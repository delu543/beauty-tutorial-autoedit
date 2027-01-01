"""Only local, explicitly cleared tracks. The register is never part of delivery."""

import math
import re
from datetime import date

from .paths import probe, read, require, sha, within
from .preferences import atomic, home, locked, revise


def files():
    root = within(home(), "music")
    tracks = within(root, "tracks")
    tracks.mkdir(mode=0o700, parents=True, exist_ok=True)
    return within(root, "library.json"), tracks


def valid(track, platform):
    require(
        track.get("authorized") is True and platform and platform in track["platforms"],
        "Select a track licensed for this platform",
    )
    if track.get("until"):
        require(date.fromisoformat(track["until"]) >= date.today(), "Music clearance expired")
    require(track["license"].strip() and track["mood"].strip(), "Missing music rights or mood")


def register(identifier, filename, license, platforms, mood, until, confirmed):
    require(
        confirmed and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", identifier),
        "Confirm rights and use a simple track ID",
    )
    registry, folder = files()
    require(
        isinstance(filename, str) and "/" not in filename and not (folder / filename).is_symlink(),
        "Use a filename inside music/tracks",
    )
    file = within(folder, filename)
    require(
        file.is_file()
        and file.suffix.lower()
        in (".wav", ".flac", ".mp3", ".aac", ".m4a", ".aiff", ".opus", ".ogg"),
        "Use a local audio file",
    )
    meta = probe(file)
    require(any(s["codec_type"] == "audio" for s in meta["streams"]), "Missing audio")
    require(platforms and all(p.strip() for p in platforms), "List authorized platforms")
    item = dict(
        file=filename,
        sha256=sha(file),
        license=license,
        platforms=platforms,
        mood=mood,
        until=until,
        authorized=True,
        seconds=float(meta["format"]["duration"]),
    )
    valid(item, platforms[0])
    with locked(registry.parent):
        data = read(registry) if registry.exists() else {}
        require(identifier not in data, "Use a new track ID for a new clearance")
        data[identifier] = item
        atomic(registry, data)
    return identifier


def revoke(identifier, confirmed):
    require(confirmed, "Confirm withdrawal")
    path, _ = files()
    with locked(path.parent):
        index = read(path)
        index[identifier]["authorized"] = False
        atomic(path, index)


def select(platform, mood=None, identifier=None):
    path, folder = files()
    index = read(path) if path.exists() else {}
    for name, item in sorted(index.items()):
        if identifier and identifier != name:
            continue
        if mood and mood.casefold() not in item["mood"].casefold():
            continue
        try:
            valid(item, platform)
            src = within(folder, item["file"])
            require(src.is_file() and sha(src) == item["sha256"], "Track has changed")
        except (KeyError, ValueError, OSError, TypeError):
            continue
        yield name, src, item


def use(directory, platform, identifier=None, mood=None, offset=0):
    from .intake import independent_copy
    from .project import Project

    require(math.isfinite(offset) and offset >= 0, "Invalid track offset")
    p = Project(directory)
    with locked(within(p.base, "notes")):
        original = read(p.file)
        require(original == p.data, "Edit changed, retry selection")
        p.data["music"] = []
        p.compile()
        if not identifier and not mood:
            mood = p.direction.get("bed_mood")
        require(identifier or mood, "Choose a track or an approved mood")
        for name, src, info in select(platform, mood, identifier):
            if info["seconds"] + 1e-6 < offset + p.duration:
                continue
            key = "bed_" + info["sha256"][:20]
            target = within(p.inputs, key + src.suffix.lower())
            if not target.exists():
                independent_copy(src, target)
            require(sha(target) == info["sha256"], "Track changed during selection")
            new = read(p.file)
            require(
                new == original and new["media"].get(key, target.name) == target.name,
                "Edit changed",
            )
            new["media"][key] = target.name
            new["platform"] = platform
            new["music"] = [
                dict(
                    src=key,
                    start=offset,
                    stop=offset + p.duration,
                    at=0,
                    authorized=True,
                    fade=[min(0.4, p.duration / 5), min(0.9, p.duration / 3)],
                    clearance=dict(id=name, record=info, platform=platform),
                )
            ]
            revise(p.file, within(p.base, "notes/revisions"), original, new)
            print("Selected authorized local track", name)
            return
        raise ValueError("No suitable authorized track of sufficient length. Edit unchanged.")


def verify_clip(path, clip, platform, replay=False):
    note = clip.get("clearance")
    if not note:
        require(
            not clip["src"].startswith("bed_") and not path.name.startswith("bed_"),
            "Library track needs its recorded clearance",
        )
        return
    recorded = note["record"]
    require(
        platform == note["platform"] and sha(path) == recorded["sha256"], "Wrong track or platform"
    )
    # Historical recheck uses the original evidence. New production also checks current clearance.
    if not replay:
        valid(recorded, platform)
        index, folder = files()
        registered = within(folder, recorded["file"])
        require(
            index.is_file()
            and read(index).get(note["id"]) == recorded
            and registered.is_file()
            and sha(registered) == recorded["sha256"],
            "Missing, withdrawn or modified music authorization",
        )
