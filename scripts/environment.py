"""A read-only check is intentionally separate from installation."""

import os
import platform
import shutil
import subprocess as sp
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.paths import HOME, NATIVE, ROOT, cmd, read, require, sha

fonts = read(ROOT / "licenses/fonts.json")
asr = read(ROOT / "licenses/transcription.json")


def assets(install=False):
    queue = []
    for role, record in fonts["families"].items():
        require(
            sha(ROOT / "licenses" / f"{role}-OFL.txt") == record["ofl_sha256"],
            "License checksum: " + role,
        )
        url = (
            "https://raw.githubusercontent.com/google/fonts/"
            + fonts["revision"]
            + "/ofl/"
            + quote(record["path"])
        )
        queue.append((HOME / "fonts" / (role + ".ttf"), url, record["sha256"]))
    for name, key in asr["sha256"].items():
        queue.append(
            (
                HOME / "asr" / name,
                "https://huggingface.co/"
                + asr["repo"]
                + "/resolve/"
                + asr["revision"]
                + "/"
                + name,
                key,
            )
        )
    for p, url, key in queue:
        if p.exists() and sha(p) == key:
            continue
        require(install, "Missing or modified asset: " + p.name)
        p.parent.mkdir(exist_ok=True, parents=True)
        print("fetch", p.name, flush=True)
        tmp = p.with_suffix(p.suffix + ".part")
        if shutil.which("curl"):
            cmd(
                "curl",
                "--fail",
                "--location",
                "--proto",
                "=https",
                "--retry",
                "3",
                "--max-time",
                "300",
                "-sS",
                url,
                "-o",
                tmp,
            )
        else:
            with urlopen(url, timeout=240) as src, tmp.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        require(sha(tmp) == key, "Checksum mismatch: " + p.name)
        tmp.replace(p)
    return "4 pinned fonts + OFL, 4 ASR files (SHA-256)"


def compile_local():
    NATIVE.parent.mkdir(parents=True, exist_ok=True)
    src = ROOT / "engine/native/叠印.c"
    cc = shutil.which(os.environ.get("CC", "cc"))
    if cc:
        flag = "-dynamiclib" if platform.system() == "Darwin" else "-shared"
        tmp = NATIVE.with_suffix(".part")
        result = sp.run([cc, "-O3", "-std=c99", "-fPIC", flag, str(src), "-o", str(tmp)])
        if not result.returncode:
            tmp.replace(NATIVE)
            NATIVE.with_suffix(".sha256").write_text(sha(src))
            return
    print("Compiler unavailable. NumPy fallback available.")


def install_media():
    import imageio_ffmpeg

    key = binary("node", "-p", 'process.platform+"-"+process.arch')
    probe = HOME / "node/node_modules/@ffprobe-installer" / key / "ffprobe"
    require(probe.is_file(), "Install a native ffprobe and ffmpeg with libx264 on PATH")
    probe.chmod(probe.stat().st_mode | 0o500)
    for name, src in [("ffmpeg", imageio_ffmpeg.get_ffmpeg_exe()), ("ffprobe", probe)]:
        source = Path(src).resolve(strict=True)
        dest = HOME / "bin" / name
        if dest.is_symlink():
            require(HOME in dest.resolve().parents, "Refusing to replace a non-runtime link")
            if source == dest.resolve():
                continue
            dest.unlink()
        if not dest.exists():
            dest.symlink_to(source)


def binary(*args):
    return cmd(*args, capture=True, text=True).strip().splitlines()[0]


def packages():
    from importlib.metadata import version

    for line in (ROOT / "requirements.txt").read_text().splitlines():
        if "==" not in line:
            continue
        k, v = line.split("==")
        require(version(k) == v, k + " must be " + v)
    from importlib import import_module

    for dependency in ("numpy", "scipy.signal", "cv2", "PIL.ImageFont", "yaml", "fontTools"):
        import_module(dependency)
    cmd(sys.executable, "-I", "-m", "pip", "check", capture=True)
    return platform.python_version() + " | isolated venv, dependency checks passed"


def speech():
    from faster_whisper import WhisperModel

    model = WhisperModel(
        str(HOME / "asr"), device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True
    )
    return "local model " + ("multilingual" if model.model.is_multilingual else "monolingual")


def media():
    from engine.codec import choose

    require(
        "-fps_mode" in cmd("ffmpeg", "-hide_banner", "-h", "full", capture=True, text=True),
        "FFmpeg needs -fps_mode. Run setup to install a compatible version.",
    )
    return (
        binary("ffmpeg", "-version").split(" Copyright")[0]
        + " / "
        + binary("ffprobe", "-version").split(" Copyright")[0]
        + " | 4K "
        + choose(3840)
        + " | "
        + choose(1920, "libx264")
    )


def overlay():
    import numpy as np

    from engine.overlay import blend, native

    rng = np.random.default_rng(1)
    a = rng.integers(0, 256, size=(28, 54, 3), dtype="uint8")
    b = a.copy()
    z = rng.integers(0, 256, size=(19, 32, 4), dtype="uint8")
    blend(a, z, 10, 5, 0.76)
    blend(b, z, 10, 5, 0.76, True)
    require(np.array_equal(a, b), "Alpha mismatch")
    return "native = NumPy" if native else "NumPy fallback"


def browser():
    want = read(ROOT / "package.json")["dependencies"]["playwright"]
    node = command_node = binary("node", "--version")
    require(int(command_node[1:].split(".")[0]) >= 20, "Need Node >=20")
    require(
        read(HOME / "node/node_modules/playwright/package.json")["version"] == want,
        "Wrong Playwright version",
    )
    return (
        node
        + " | Playwright "
        + want
        + " | "
        + binary("node", ROOT / "scripts/browser.cjs", "--probe")
    )


def check():
    errors = 0
    for label, fn in [
        ("Python", packages),
        ("Assets", assets),
        ("ASR", speech),
        ("Codec", media),
        ("Overlay", overlay),
        ("Browser", browser),
        ("Contract", contract),
    ]:
        try:
            print("PASS", label, fn(), flush=True)
        except Exception as exc:
            print("FAIL", label, str(exc)[:350], file=sys.stderr)
            errors += 1
    if errors:
        sys.exit(
            "Run scripts/setup.sh. Check network, disk, CPU packages and browser dependencies for failed items."
        )
    print("PASS environment 7/7")


def contract():
    from engine.baseline import verify

    return verify()


if __name__ == "__main__":
    if sys.argv[1:] == ["--install"]:
        assets(True)
        compile_local()
    elif sys.argv[1:] == ["--media"]:
        install_media()
    else:
        check()
