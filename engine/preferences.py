"""Private, per-creator settings. Read once on intake, never on an existing edit."""

import fcntl
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .paths import dump, external, read, require, within
from .style import KINDS, LOCAL, validate


def home():
    root = Path(
        os.environ.get("BEAUTY_CREATOR_HOME") or Path.home() / "BeautyProjects" / ".creator"
    ).expanduser()
    require(
        root.is_absolute() and not root.is_symlink(), "Use an absolute, unlinked creator folder"
    )
    root = external(root)
    for parent in (root, *root.parents):
        require(
            not (parent / ".git").exists() and not (parent / "engine-lock.json").exists(),
            "Keep creator settings outside Git and edit projects",
        )
    return root


def atomic(path, value):
    require(not path.is_symlink(), "Refuse linked configuration")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as out:
        json.dump(value, out, ensure_ascii=False, indent=2, allow_nan=False)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())
    Path(out.name).replace(path)


@contextmanager
def locked(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with within(root, ".edit.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        yield


def check(data):
    require(isinstance(data, dict) and data.keys() <= {"all", *KINDS}, "Unknown creator scope")
    for prefs in data.values():
        require(isinstance(prefs, dict), "Expected preference object")
        rest = dict(prefs)
        require(rest.pop("pace", "natural") in ("gentle", "natural", "brisk"), "Invalid pace")
        require(type(rest.pop("keep_phrases", True)) is bool, "Expected keep_phrases flag")
        mood = rest.pop("bed_mood", "")
        require(
            isinstance(mood, str) and len(mood) <= 48 and mood.isprintable(), "Use a short mood"
        )
        validate(rest)
    return data


def load():
    path = within(home(), "preferences.json")
    return check(read(path)) if path.is_file() else {}


def revise(path, history, old, new, undo=False):
    history.mkdir(mode=0o700, exist_ok=True, parents=True)
    if undo:
        entries = sorted(history.glob("*.json"), reverse=True)
        undone = set()
        for entry in entries:
            item = read(within(history, entry.name))
            if item.get("undoes"):
                undone.add(item["undoes"])
            elif entry.name not in undone:
                require(item["after"] == old, "Current settings changed outside the editor")
                new = item["before"]
                undo = entry.name
                break
        else:
            raise ValueError("No earlier revision")
    if new == old:
        return old
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    dump(history / (stamp + ".json"), dict(before=old, after=new, undoes=undo or None))
    atomic(path, new)
    return new


def update(scope, patch, confirmed, undo=False):
    require(confirmed, "Confirm the lasting preference with the creator first")
    root = home()
    with locked(root):
        old = load()
        new = dict(old)
        if not undo:
            require(isinstance(patch, dict) and patch, "Missing preference change")
            current = dict(new.get(scope, {}))
            for k, v in patch.items():
                if v is None:
                    current.pop(k, None)
                else:
                    current[k] = v
            new[scope] = current
        return revise(
            within(root, "preferences.json"), within(root, "history"), old, check(new), undo
        )


def tune(project, patch, target=None, undo=False):
    from .project import Project

    root = external(project)
    require(root.is_dir(), "Unknown project")
    with locked(within(root, "notes")):
        current = Project(root)
        old = current.data
        new = read(current.file)
        if not undo:
            obj = new
            group = None
            if target:
                group, _, index = target.partition(":")
                require(
                    group in LOCAL
                    and index.isdigit()
                    and 1 <= int(index) <= len(new.get(group, [])),
                    "Use a one-based target, e.g. layers:1",
                )
                obj = new[group][int(index) - 1]
            require(isinstance(patch, dict) and patch, "Missing adjustment")
            values = obj.setdefault("style_overrides", {})
            for k, v in patch.items():
                if v is None:
                    values.pop(k, None)
                else:
                    values[k] = v
            validate(values, group)
            if group == "layers":
                require(
                    all(
                        {"mist": "mist_opacity", "note": "notes"}.get(obj["kind"]) == k
                        for k in values
                    ),
                    "Choose the matching layer",
                )
        revise(current.file, within(root, "notes/revisions"), old, new, undo)
        print("Updated this edit only:", current.file)
