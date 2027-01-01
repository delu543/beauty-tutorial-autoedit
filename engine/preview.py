"""Seek only intersecting shots. Slice a verified full mix to keep its gain and fades."""

import hashlib
import json
import math
import subprocess as sp
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from time import perf_counter

import cv2

from .art import Layers
from .audio import mix
from .codec import COLOR, TAG
from .paths import RATE, ROOT, dump, probe, read, require, sha, within
from .picture import stream
from .preferences import atomic, locked


def position(text):
    parts = list(map(float, str(text).split(":")))
    require(
        1 <= len(parts) <= 3
        and all(math.isfinite(v) and v >= 0 for v in parts)
        and all(v < 60 for v in parts[1:]),
        "Use seconds, MM:SS or HH:MM:SS",
    )
    return sum(n * 60**i for i, n in enumerate(reversed(parts)))


def audio_id(p):
    tracks = {k: p.data.get(k, []) for k in ("voice", "music")}
    stats = {}
    for group in tracks.values():
        for clip in group:
            key = clip["src"]
            path = p.media[key]
            st = path.stat()
            stats[key] = [path.name, st.st_size, st.st_ino, st.st_mtime_ns, st.st_ctime_ns]
    raw = json.dumps(
        [sha(ROOT / "release.json"), p.duration, tracks, stats, p.style["audio"]], sort_keys=True
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def remember(p, run):
    path = run / "work/mix.wav"
    # This index is only used by previews. Master renders always read original audio.
    atomic(
        within(p.base, "notes/preview-audio.json"),
        dict(key=audio_id(p), file=str(path.relative_to(p.base)), sha256=sha(path)),
    )


def full_mix(p, out):
    index = within(p.base, "notes/preview-audio.json")
    with locked(within(p.base, "notes/preview-audio")):
        if index.exists():
            entry = read(index)
            if entry["key"] == audio_id(p):
                wav = within(p.base, entry["file"])
                if wav.is_file() and sha(wav) == entry["sha256"]:
                    return wav, True
        (out / "qc").mkdir()
        (out / "work").mkdir()
        mix(p, out)
        remember(p, out)
        return out / "work/mix.wav", False


def preview(p, start, end):
    began = perf_counter()
    fps = p.canvas.fps
    a, b = round(position(start) * fps), min(p.frames, round(position(end) * fps))
    require(0 <= a < b <= p.frames, "Preview interval outside this edit")
    folder = within(p.base, "previews")
    folder.mkdir(mode=0o700, exist_ok=True)
    out = Path(mkdtemp(dir=folder, prefix=f"{a}-{b}-"))
    cv2.setNumThreads(3)
    layers = Layers(p).reduced(a / fps, b / fps, 3)
    wav, cached = full_mix(p, out)
    w, h = p.canvas.at(1280)
    with TemporaryDirectory(dir=out) as tmp:
        mp4 = Path(tmp) / "sample.mp4"
        args = [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-nostdin",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-ss",
            str(a / fps),
            "-t",
            str((b - a) / fps),
            "-i",
            str(wav),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-filter_threads",
            "2",
            "-vf",
            "scale=iw:ih:in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p,setsar=1",
            "-c:v",
            "libx264",
            "-crf",
            "17",
            "-preset",
            "veryfast",
            "-threads",
            "4",
            *COLOR,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            str(RATE),
            *TAG,
            str(mp4),
        ]
        with sp.Popen(args, stdin=sp.PIPE) as proc:
            try:
                for rgb in stream(p, None, layers, a, b, 3):
                    proc.stdin.write(memoryview(rgb).cast("B"))
                proc.stdin.close()
                require(proc.wait() == 0, "Preview encode failed")
            finally:
                if proc.poll() is None:
                    proc.terminate()
        v, s = probe(mp4)["streams"]
        require(
            v["codec_type"] == "video"
            and int(v["nb_frames"]) == b - a
            and s["codec_type"] == "audio"
            and abs(float(s["duration"]) - (b - a) / fps) < 1 / fps,
            "Preview sync failed",
        )
        mp4.replace(out / "sample.mp4")
    result = dict(
        file=str(out / "sample.mp4"),
        preview_only=True,
        start=a / fps,
        end=b / fps,
        frames=b - a,
        fps=fps,
        audio_reused=cached,
        source_mix=sha(wav),
        seconds=round(perf_counter() - began, 3),
    )
    dump(out / "request.json", p.raw)
    dump(out / "preview.json", result)
    print(json.dumps(result, ensure_ascii=False))
    return result
