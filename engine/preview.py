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


def full_mix(p, out, cache_only=False):
    index = within(p.base, "notes/preview-audio.json")
    with locked(within(p.base, "notes/preview-audio")):
        if index.exists():
            entry = read(index)
            if entry["key"] == audio_id(p):
                wav = within(p.base, entry["file"])
                if wav.is_file() and sha(wav) == entry["sha256"]:
                    return wav, True
        if cache_only:
            return None, False
        (out / "qc").mkdir()
        (out / "work").mkdir()
        mix(p, out)
        remember(p, out)
        return out / "work/mix.wav", False


def audition(p, out, begin, end):
    """Bound the work to this window. Never label local gain as a verified master."""
    import numpy as np
    from scipy.io import wavfile

    from .audio import amp, limit, n, pcm, rms, shape, smooth_voice

    lo, hi = max(0, begin - 0.75), min(p.duration, end + 0.75)
    result = np.zeros((n(hi) - n(lo), 2), dtype="f")
    for group, target, default in (("voice", -18, (0.006, 0.008)), ("music", -37, (0.4, 0.9))):
        wave = np.zeros_like(result)
        for clip in p.data.get(group, []):
            length = clip["stop"] - clip["start"]
            start = max(lo, clip["at"])
            stop = min(hi, clip["at"] + length)
            if stop - start <= 0.031:
                continue
            delta = start - clip["at"]
            segment = dict(
                clip, start=clip["start"] + delta, stop=clip["start"] + stop - clip["at"]
            )
            samples = pcm(p.media[clip["src"]], segment)
            t = np.arange(len(samples)) / RATE + delta
            for times, dur in zip((t, length - t), clip.get("fade", default)):
                if dur > 0:
                    samples *= np.sin(np.clip(times / dur, 0, 1) * np.pi / 2)[:, None] ** 2
            shape(samples, [(a - delta, v) for a, v in clip.get("curve", [])])
            i = n(start) - n(lo)
            window = wave[i : i + len(samples)]
            window += samples[: len(window)]
        if np.any(wave):
            if group == "voice":
                wave = smooth_voice(wave, p.style["audio"])
            wave *= amp(min(12, target - rms(wave)))
            result += wave
    y = limit(result, p.style["audio"]["ceiling"])
    path = out / "audition.wav"
    wavfile.write(path, RATE, y[n(begin) - n(lo) : n(end) - n(lo)].astype("f"))
    return path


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
    wav, cached = full_mix(p, out, cache_only=p.duration > max(30, (b - a) / fps + 4))
    local = wav is None
    if local:
        wav = audition(p, out, a / fps, b / fps)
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
            str(0 if local else a / fps),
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
        audio_mode="local-audition" if local else "full-mix",
        source_mix=sha(wav),
        seconds=round(perf_counter() - began, 3),
    )
    dump(out / "request.json", p.raw)
    dump(out / "preview.json", result)
    print(json.dumps(result, ensure_ascii=False))
    return result
