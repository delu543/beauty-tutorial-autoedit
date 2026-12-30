"""All generated state belongs to the selected project or the isolated runtime."""

import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path

from . import __version__

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(
    os.getenv("BEAUTY_HOME")
    or Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
    / "beauty-tutorial-autoedit"
    / (__version__ + "-" + platform.system() + "-" + platform.machine())
).resolve()
NATIVE = HOME / "bin" / "overlay.so"
W, H, FPS, RATE = 3840, 2160, 25, 48000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def dump(p, data):
    Path(p).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def sha(p):
    with Path(p).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def within(root, part):
    root = Path(root).resolve()
    out = (root / part).resolve()
    require(out != root and root in out.parents, f"Path outside allowed directory: {part}")
    return out


def external(p):
    p = Path(p).expanduser().resolve()
    for base in (ROOT, HOME):
        require(
            p != base and base not in p.parents, "Keep the project outside the engine and runtime"
        )
    return p


def cmd(*args, capture=False, **kw):
    return subprocess.run(
        list(map(str, args)), check=True, stdout=subprocess.PIPE if capture else None, **kw
    ).stdout


def probe(path):
    return json.loads(
        cmd(
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            path,
            capture=True,
        )
    )


def fmt(t):
    ms = round(1000 * t)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def stamp(t):
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"
