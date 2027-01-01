#!/usr/bin/env python3
"""Codex onboarding and project routing. This launcher uses only Python's standard library."""

import argparse
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess as sp
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

NAME = "beauty-tutorial-autoedit"
UPSTREAM = "https://github.com/delu543/beauty-tutorial-autoedit.git"
HERE = Path(__file__).resolve().parents[1]
BASE = (
    Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
)
STORE = BASE / NAME / "versions"
ENTRY = BASE / "skills" / NAME


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version(s):
    check(
        isinstance(s, str) and re.fullmatch(r"1\.(0|[1-9]\d*)\.(0|[1-9]\d*)", s),
        "Unsupported release",
    )
    return tuple(map(int, s.split(".")))


def parse_tags(output):
    tags = {}
    for line in output.splitlines():
        found = re.fullmatch(
            r"([0-9a-f]{40})\s+refs/tags/v(1\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*))(\^\{\})?",
            line,
        )
        if not found:
            continue
        oid, v, peeled = found.groups()
        if version(v) >= (1, 1, 0) and (peeled or v not in tags):
            tags[v] = oid
    check(tags, "No compatible stable release")
    latest = max(tags, key=version)
    return latest, tags[latest]


def git(*args, timeout=18):
    # Public distribution uses anonymous HTTPS, without the caller's GitHub login.
    # Keep mirror variables in runtime_env for asset downloads only.
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_")
        and k not in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "SSH_ASKPASS")
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0"
    )
    return sp.run(
        [
            "git",
            "-c",
            "credential.helper=",
            "-c",
            "credential.interactive=false",
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.https.allow=always",
            "-c",
            "advice.detachedHead=false",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        cwd=Path("/"),
    ).stdout.strip()


def archive_mode():
    return os.environ.get("BEAUTY_TRANSPORT") == "archive"


def public(url, limit, timeout=30):
    # No Git, login, stored credentials or command-line tools on a new Mac.
    body = sp.run(
        [
            "curl",
            "-qfsSL",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--retry",
            "2",
            "--max-time",
            str(timeout),
            "--max-filesize",
            str(limit),
            url,
        ],
        check=True,
        timeout=3 * timeout + 10,
        stdout=sp.PIPE,
    ).stdout
    check(0 < len(body) <= limit, "Unexpected GitHub response size")
    return body


def unpack(body, target, oid):
    check(re.fullmatch("[0-9a-f]{40}", oid), "Invalid commit")
    prefix = NAME + "-" + oid + "/"
    target.mkdir(mode=0o700)
    names = set()
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        check(z.comment == oid.encode("ascii"), "Archive commit mismatch")
        check(
            len(z.infolist()) <= 1200
            and sum(f.file_size for f in z.infolist()) < 12_000_000,
            "Unexpected release size",
        )
        for f in z.infolist():
            check(f.filename.startswith(prefix), "Wrong archive root")
            mode = f.external_attr >> 16
            check(not stat.S_ISLNK(mode), "No linked release entries")
            if f.is_dir():
                continue
            name = f.filename[len(prefix) :]
            dest = target / name
            check(
                name
                and name != ".git"
                and ".git" not in Path(name).parts
                and not Path(name).is_absolute()
                and ".." not in Path(name).parts
                and dest.resolve() == dest
                and target in dest.parents
                and f.file_size <= 256 * 1024,
                "Invalid release path",
            )
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as output:
                output.write(z.read(f))
            dest.chmod(0o700 if mode & 0o111 else 0o600)
            names.add(name)
    return sorted(names)


def public_refs(data):
    """Read the public smart-HTTP advertisement even without a git executable."""
    refs = []
    while data:
        check(len(data) >= 4, "Truncated git advertisement")
        n = int(data[:4], 16)
        if n == 0:
            data = data[4:]
            continue
        check(4 <= n <= len(data), "Bad git advertisement")
        row, data = data[4:n].split(b"\0", 1)[0].strip(), data[n:]
        if b" refs/tags/v1." in row:
            refs.append(row.decode("ascii", errors="replace"))
    return parse_tags("\n".join(refs))


def latest():
    if archive_mode():
        v, oid = public_refs(
            public(UPSTREAM + "/info/refs?service=git-upload-pack", 1048576, 12)
        )
        check(
            version(v) >= (1, 4, 0),
            "The public tag list has not updated yet. Retry later.",
        )
        return v, oid
    return parse_tags(git("ls-remote", "--tags", UPSTREAM, "refs/tags/v1.*"))


def files(root, v):
    path = root / "release.json"
    check(not path.is_symlink(), "Refuse linked inventory")
    meta = read(path)
    check(
        meta["version"] == v and read(root / "package.json")["name"] == NAME,
        "Unexpected release",
    )
    names = meta["files"]
    check(
        {
            "SKILL.md",
            "scripts/beauty",
            "scripts/client.py",
            "scripts/setup.sh",
            "references/regression-guard.md",
        }
        <= names.keys(),
        "Incomplete release",
    )
    for name, h in names.items():
        p = root / name
        check(
            not Path(name).is_absolute()
            and ".." not in Path(name).parts
            and p.resolve() == p
            and p.is_file()
            and digest(p) == h,
            "Release checksum mismatch",
        )
    return sorted([*names, "release.json"])


def managed(root):
    return (
        root.name == NAME
        and root.parent.parent == STORE
        and (root.parent / "installed.json").is_file()
    )


def current():
    if not ENTRY.is_symlink() and not ENTRY.exists():
        return None
    check(
        ENTRY.is_symlink() and managed(ENTRY.resolve()),
        "Existing custom skill left unchanged. Use its checkout or a separate Codex home.",
    )
    root = ENTRY.resolve()
    marker = read(root.parent / "installed.json")
    check(
        marker["inventory"] == digest(root / "release.json"),
        "Changed installed inventory",
    )
    files(root, marker["version"])
    return root


def runtime_env():
    # A managed installation always selects the cache corresponding to its own release.
    return {k: v for k, v in os.environ.items() if k != "BEAUTY_HOME"}


def validate(root, install):
    env = runtime_env()
    script = root / "scripts/setup.sh"
    full = env.get("BEAUTY_CORE_ONLY") != "1" or version(
        read(root / "package.json")["version"]
    ) < (
        1,
        3,
        0,
    )

    def run(*args):
        return sp.run([script, *args], cwd=root, env=env, stdout=sys.stderr, check=True)

    check_flag = "--check" if full else "--check-core"
    if not install:
        try:
            run(check_flag)
        except sp.CalledProcessError:
            install = True
    if install:
        run(*([] if full else ["--core"]))
        run(check_flag)
    sp.run(
        [root / "scripts/beauty", "test"],
        cwd=root,
        env=env,
        check=True,
        stdout=sys.stderr,
    )


def stage(v, oid):
    version(v)
    target = STORE / ("v" + v)
    if target.exists():
        record = read(target / "installed.json")
        check(
            record
            == dict(
                version=v, commit=oid, inventory=digest(target / NAME / "release.json")
            ),
            "Conflicting release already present",
        )
        files(target / NAME, v)
        validate(target / NAME, False)
        return target / NAME
    with TemporaryDirectory(dir=STORE) as staging:
        tmp = Path(staging)
        source = tmp / "checkout"
        if archive_mode():
            check(re.fullmatch("[0-9a-f]{40}", oid), "Invalid archive identifier")
            archive = public(
                "https://codeload.github.com/delu543/beauty-tutorial-autoedit/zip/"
                + oid,
                8000000,
                120,
            )
            inventory = unpack(archive, source, oid)
        else:
            git(
                "clone",
                "--quiet",
                "--depth",
                "1",
                "--branch",
                "v" + v,
                UPSTREAM,
                str(source),
                timeout=120,
            )
            check(
                git("-C", str(source), "rev-parse", "HEAD") == oid,
                "Release changed while downloading",
            )
            inventory = sorted(
                git("-C", str(source), "ls-files", "-z").strip("\0").split("\0")
            )
        approved = files(source, v)
        check(inventory == approved, "Unexpected files in release")
        ready = tmp / "validated"
        root = ready / NAME
        for name in approved:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, root / name)
            (root / name).chmod(0o700 if os.access(source / name, os.X_OK) else 0o600)
        files(root, v)
        validate(root, True)
        (ready / "installed.json").write_text(
            json.dumps(
                dict(version=v, commit=oid, inventory=digest(root / "release.json"))
            ),
            encoding="utf8",
        )
        ready.rename(target)
    return target / NAME


def sync():
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    ENTRY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STORE.parent / "installer.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = current()
        v, oid = latest()
        if previous:
            state = read(previous.parent / "installed.json")
            if version(v) <= version(state["version"]):
                check(
                    v != state["version"] or state["commit"] == oid,
                    "A published tag changed. Keep the installed copy.",
                )
                return previous
        root = stage(v, oid)
        check(current() == previous, "Skill location changed during setup")
        if previous:
            with TemporaryDirectory(dir=ENTRY.parent) as d:
                link = Path(d) / "active"
                link.symlink_to(root, target_is_directory=True)
                link.replace(ENTRY)
        else:
            ENTRY.symlink_to(root, target_is_directory=True)
        return root


def runtime_missing(root):
    ver = read(root / "package.json")["version"]
    cache = (
        Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        / NAME
        / (ver + "-" + os.uname().sysname + "-" + os.uname().machine)
    )
    required = ["venv/bin/python", "toolchain/ffmpeg", "toolchain/ffprobe"]
    if (cache / "node/node_modules/playwright/package.json").is_file():
        required.append("toolchain/node")
    if not all(
        (cache / p).is_file() and os.access(cache / p, os.X_OK) for p in required
    ):
        return True
    if version(ver) >= (1, 4, 0):
        model = read(root / "licenses/transcription.json")
        if not all((cache / "asr" / f).is_file() for f in model["sha256"]):
            return True
        if not all(
            (cache / "fonts" / (f + ".ttf")).is_file()
            for f in ("sans", "serif", "grotesk", "book")
        ):
            return True
    return False


def for_new(offline=False):
    # Direct author checkouts stay on their selected Git branch.
    if not managed(HERE):
        return HERE
    root = current()
    check(root is not None, "Missing installation")
    if offline:
        return root
    try:
        return sync()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        sp.SubprocessError,
        zipfile.BadZipFile,
    ) as problem:
        print(
            "Update unavailable. Keeping verified installation.",
            type(problem).__name__,
            file=sys.stderr,
        )
        return root


def resume(project):
    lock = read(project / "engine-lock.json")
    v = lock["version"]
    version(v)
    candidates = [HERE, STORE / ("v" + v) / NAME]
    for root in candidates:
        if (root / "release.json").is_file() and digest(root / "release.json") == lock[
            "manifest"
        ]:
            files(root, v)
            return root
    raise ValueError(
        "Original version missing. Restore the exact release v"
        + v
        + " before resuming."
    )


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(dest="mode", required=True)
    install = commands.add_parser("install")
    install.add_argument("--core", action="store_true")
    install.add_argument("--offline", action="store_true")
    commands.add_parser("recent")
    start = commands.add_parser("start")
    start.add_argument("--offline", action="store_true")
    start.add_argument("--direct", action="store_true")
    start.add_argument("--project", type=Path)
    start.add_argument("files", nargs="+")
    commands.add_parser("resume").add_argument("project", type=Path)
    a = p.parse_args()
    if a.mode == "install":
        if a.core:
            os.environ["BEAUTY_CORE_ONLY"] = "1"
        prior = current()
        root = prior if a.offline else sync()
        check(root is not None, "No local installation")
        if root == prior:
            if a.offline:
                flag = "--check-core" if a.core else "--check"
                sp.run(
                    [root / "scripts/setup.sh", flag],
                    cwd=root,
                    env=runtime_env(),
                    check=True,
                    stdout=sys.stderr,
                )
                sp.run(
                    [root / "scripts/beauty", "test"],
                    cwd=root,
                    env=runtime_env(),
                    check=True,
                    stdout=sys.stderr,
                )
            else:
                validate(root, False)
    elif a.mode == "recent":
        parent = Path.home() / "BeautyProjects"
        items = []
        if parent.is_dir():
            for project in parent.iterdir():
                if (
                    project.name.startswith(".")
                    or project.is_symlink()
                    or not project.is_dir()
                ):
                    continue
                try:
                    d = read(project / "project.json")
                    version_id = read(project / "engine-lock.json")["version"]
                    runs = [
                        f
                        for f in (project / "runs").iterdir()
                        if not f.is_symlink() and (f / "qc/evidence.json").is_file()
                    ]
                    last = max(runs, key=lambda f: f.stat().st_mtime, default=None)

                    def released(run):
                        q = run / "qc"
                        try:
                            proof = read(q / "handoff.json")
                            return (
                                proof["candidate"] == digest(q / "evidence.json")
                                and proof["review"] == digest(q / "review.json")
                                and proof["episode"]
                                == digest(run / "work/episode.json")
                            )
                        except (KeyError, TypeError, ValueError, OSError):
                            return False

                    approved = max(
                        (r for r in runs if released(r)),
                        key=lambda r: (r / "qc/handoff.json").stat().st_mtime,
                        default=None,
                    )
                    items.append(
                        dict(
                            last_handoff=approved.name if approved else None,
                            run_state="recorded"
                            if last and last == approved
                            else "candidate"
                            if last
                            else "project",
                            project=str(project),
                            title=str(d.get("title", ""))[:100],
                            version=version_id,
                            run=last.name if last else None,
                            modified=max(
                                (project / "project.json").stat().st_mtime,
                                last.stat().st_mtime if last else 0,
                            ),
                        )
                    )
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    continue
        print(
            json.dumps(
                sorted(items, key=lambda d: d["modified"], reverse=True)[:15],
                ensure_ascii=False,
            )
        )
        return
    elif a.mode == "resume":
        root = resume(a.project.expanduser().resolve())
    else:
        root = for_new(a.offline)
        if managed(root) and not a.offline and runtime_missing(root):
            validate(root, False)
        dest = a.project or Path.home() / "BeautyProjects" / datetime.now().strftime(
            "%Y%m%d-%H%M%S-%f"
        )
        sp.run(
            [
                root / "scripts/beauty",
                "intake",
                dest.expanduser().resolve(),
                *map(lambda f: Path(f).expanduser().absolute(), a.files),
            ],
            check=True,
            env=runtime_env() if managed(root) else None,
        )
        if a.direct:
            check(
                version(read(root / "package.json")["version"]) >= (1, 3, 0),
                "This engine only supports intake.",
            )
            sp.run(
                [
                    root / "scripts/beauty",
                    "direct",
                    dest.expanduser().resolve(),
                    "--apply",
                ],
                check=True,
                env=runtime_env() if managed(root) else None,
            )
    print(
        json.dumps(
            {
                "version": read(root / "release.json")["version"],
                "skill": str(root / "SKILL.md"),
                "command": str(root / "scripts/beauty"),
                "managed": managed(root),
                "channel": "public-https" if managed(root) else "local-checkout",
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
