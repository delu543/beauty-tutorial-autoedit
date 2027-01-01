"""A read-only check is intentionally separate from installation."""

import os
import platform
import shutil
import subprocess as sp
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.paths import HOME, NATIVE, ROOT, cmd, read, require, sha

fonts = read(ROOT / "licenses/fonts.json")
asr = read(ROOT / "licenses/transcription.json")


def mirror_base(key, default):
    value = os.environ.get(key, "").strip() or default
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname
            and parsed.port != 0
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
            and chr(92) not in value
            and not any(c.isspace() or ord(c) < 32 for c in value)
        )
    except ValueError:
        valid = False
    require(valid, f"Set {key} to an HTTPS base without credentials, query or fragment.")
    return value.rstrip("/")


class HTTPSRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        require(
            target.scheme == "https" and target.username is None,
            "Non-HTTPS or authenticated redirect",
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, target):
    if shutil.which("curl"):
        cmd(
            "curl",
            "-q",
            "--fail",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--connect-timeout",
            "15",
            "--retry",
            "3",
            "--max-time",
            "1800",
            "--silent",
            "--show-error",
            "--output",
            target,
            url,
            stderr=sp.PIPE,
        )
    else:
        with build_opener(HTTPSRedirect()).open(url, timeout=240) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst)


def fetch_asset(p, key, setting, default, suffix, install):
    if p.is_file() and sha(p) == key:
        return
    require(install, "Missing or modified asset: " + p.name)
    url = mirror_base(setting, default) + "/" + suffix
    p.parent.mkdir(exist_ok=True, parents=True)
    if install and p.name == "model.bin":
        require(
            shutil.disk_usage(p.parent).free > 2 * 1024**3, "请为本地语音模型预留至少 2 GiB 空间"
        )
    source = setting if os.getenv(setting, "").strip() else "upstream"
    print(f"fetch {p.name} ({source})", flush=True)
    # Never publish partial downloads. Keep failed bytes out of subsequent checks.
    with TemporaryDirectory(dir=p.parent, prefix=".fetch-") as tmp:
        partial = Path(tmp) / p.name
        try:
            download(url, partial)
        except (OSError, ValueError, sp.SubprocessError) as exc:
            raise RuntimeError(
                f"Download failed for {p.name} via {source} ({type(exc).__name__}). "
                f"Check HTTPS connectivity or set {setting}. See references/onboarding.md."
            ) from None
        require(
            sha(partial) == key,
            f"SHA-256 mismatch for {p.name} via {source}. Check {setting} or use upstream. Asset not installed.",
        )
        partial.replace(p)


def assets(install=False):
    for role, record in fonts["families"].items():
        require(
            sha(ROOT / "licenses" / f"{role}-OFL.txt") == record["ofl_sha256"],
            "License checksum: " + role,
        )
        suffix = fonts["revision"] + "/ofl/" + quote(record["path"])
        fetch_asset(
            HOME / "fonts" / (role + ".ttf"),
            record["sha256"],
            "BEAUTY_FONTS_ENDPOINT",
            "https://raw.githubusercontent.com/google/fonts",
            suffix,
            install,
        )
    for name, key in asr["sha256"].items():
        suffix = asr["repo"] + "/resolve/" + asr["revision"] + "/" + name
        fetch_asset(
            HOME / "asr" / name, key, "HF_ENDPOINT", "https://huggingface.co", suffix, install
        )
    return f"4 pinned fonts + OFL, {len(asr['sha256'])} ASR files (SHA-256)"


def pin_tools(core=False):
    """Record successful lookups as private, atomic links, without copying shell PATH."""
    tools = HOME / "toolchain"
    require(not tools.is_symlink(), "Expected a real toolchain directory in the runtime")
    tools.mkdir(mode=0o700, parents=True, exist_ok=True)
    required = ("ffmpeg", "ffprobe") if core else ("ffmpeg", "ffprobe", "node", "npm")
    programs = {key: shutil.which(key) for key in required}
    if not core and os.getenv("BEAUTY_CHROME"):
        programs["browser"] = shutil.which(os.environ["BEAUTY_CHROME"])
    for name, binary_path in programs.items():
        require(binary_path, "No executable for " + name + ". Run scripts/setup.sh.")
        source = Path(binary_path).resolve(strict=True)
        dest = tools / name
        require(source.is_file() and tools not in source.parents, "Invalid program: " + name)
        if dest.is_symlink() and dest.resolve() == source:
            continue
        require(dest.is_symlink() or not dest.exists(), "Refusing to replace local file: " + name)
        with TemporaryDirectory(dir=tools) as stage:
            link = Path(stage) / name
            link.symlink_to(source)
            link.replace(dest)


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
    import base64
    import hashlib
    import tarfile

    import imageio_ffmpeg

    key = (
        sys.platform
        + "-"
        + {"aarch64": "arm64", "x86_64": "x64"}.get(platform.machine(), platform.machine())
    )
    # Core-only and full installs use the same locked platform binary.
    probe = HOME / "node/node_modules/@ffprobe-installer" / key / "ffprobe"
    if not probe.is_file():
        record = read(ROOT / "package-lock.json")["packages"].get(
            "node_modules/@ffprobe-installer/" + key
        )
        require(record, "Install ffprobe on PATH for this platform")
        probe = HOME / "media" / key / "ffprobe"
        probe.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=probe.parent) as t:
            file = Path(t) / "probe.tgz"
            download(record["resolved"], file)
            require(
                record["integrity"]
                == "sha512-"
                + base64.b64encode(hashlib.sha512(file.read_bytes()).digest()).decode(),
                "Invalid ffprobe archive",
            )
            with tarfile.open(file) as source:
                item = source.getmember("package/ffprobe")
                require(item.isfile() and item.size < 250_000_000, "Invalid ffprobe")
                with source.extractfile(item) as r, (Path(t) / "binary").open("xb") as w:
                    shutil.copyfileobj(r, w)
            (Path(t) / "binary").replace(probe)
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

    for dependency in (
        "numpy",
        "scipy.signal",
        "cv2",
        "PIL.ImageFont",
        "yaml",
        "fontTools",
        "opencc",
        "pillow_heif",
    ):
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
    from engine.color import exercise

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
        + " | "
        + exercise()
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


def check(core=False):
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
        if core and label == "Browser":
            continue
        try:
            print("PASS", label, fn(), flush=True)
        except Exception as exc:
            print("FAIL", label, str(exc)[:350], file=sys.stderr)
            errors += 1
    if errors:
        sys.exit(
            "Run scripts/setup.sh. Check network, disk, CPU packages and browser dependencies for failed items."
        )
    print("PASS core 6/6 · browser not checked" if core else "PASS environment 7/7")


def contract():
    from engine.baseline import verify

    return verify()


if __name__ == "__main__":
    if sys.argv[1:] in (["--install"], ["--install-core"]):
        assets(True)
        compile_local()
        pin_tools(sys.argv[1] == "--install-core")
    elif sys.argv[1:] == ["--media"]:
        install_media()
    else:
        check(sys.argv[1:] == ["--check-core"])
