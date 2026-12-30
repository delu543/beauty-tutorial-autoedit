"""Source-boundary checks happen on raw PCM, before any smoothing."""

import json
import math
import re
import subprocess as sp

import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.ndimage import gaussian_filter1d, maximum_filter1d

from .paths import RATE as R
from .paths import cmd, dump, require


def n(t):
    return round(t * R)


def db(x):
    return 20 * np.log10(np.maximum(1e-7, x))


def amp(x):
    return np.power(10.0, np.asarray(x) / 20)


def rms(x):
    return float(db(np.sqrt(np.mean(np.square(x, dtype="float64")))))


def measure(path):
    # loudnorm input measurements include intersample peaks.
    p = sp.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-nostdin",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-vn",
            "-af",
            "loudnorm=I=-14.5:TP=-1.3:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        check=True,
        stderr=sp.PIPE,
        text=True,
    )
    v = json.loads(re.findall(r'\{[^{}]*"input_i"[^{}]*\}', p.stderr)[-1])
    result = dict(lufs=float(v["input_i"]), true_peak=float(v["input_tp"]))
    require(all(math.isfinite(x) for x in result.values()), "Silent audio or invalid loudness")
    return result


def pcm(path, segment):
    size = n(segment["stop"]) - n(segment["start"])
    raw = cmd(
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-ss",
        segment["start"],
        "-i",
        path,
        "-t",
        size / R,
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        2,
        "-ar",
        R,
        "-f",
        "f32le",
        "-",
        capture=True,
    )
    y = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
    require(
        len(y) >= size - 2 and size > n(0.03) and np.isfinite(y).all(),
        "Truncated or invalid audio",
    )
    return np.pad(y[:size], ((0, max(0, size - len(y))), (0, 0)))


def edges(y, clip, style):
    w = n(style["edge_ms"] / 1000)
    for edge, z in [("start", y), ("stop", y[::-1])]:
        level = rms(z[:w])
        quiet = 0
        for i in range(0, min(len(y), R) - n(0.005) + 1, n(0.005)):
            if rms(z[i : i + n(0.005)]) > -35:
                break
            quiet += 5
        yield dict(
            id=clip["id"],
            src=clip["src"],
            edge=edge,
            source=clip[edge],
            at=round(clip["at"] + (0 if edge == "start" else len(y) / R), 6),
            dbfs=round(level, 2),
            quiet_ms=quiet,
            alert="audible boundary" if level > style["edge_limit"] else None,
        )


def shape(y, points):
    if not points:
        return
    t, v = np.asarray(points, dtype=float).T
    require(
        np.isfinite(t).all() and np.all(np.diff(t) > 0) and np.isfinite(v).all(),
        "Bad gain envelope",
    )
    for k in range(0, len(y), R * 4):
        sl = y[k : k + R * 4]
        sl *= amp(np.interp((np.arange(len(sl)) + k) / R, t, v)).astype("f")[:, None]


def fade(y, times):
    require(
        len(times) == 2 and min(times) >= 0 and sum(times) * R <= len(y) + 1, "Invalid fade length"
    )
    for z, t in zip((y, y[::-1]), times):
        if n(t):
            z[: n(t)] *= np.sin(np.linspace(0, np.pi / 2, n(t), dtype="f")[:, None]) ** 2


def eq(y, f, q, gain):
    a = 10.0 ** (gain / 40)
    w = 2 * math.pi * f / R
    k = math.sin(w) / (2 * q)
    mid = -2 * math.cos(w)
    return signal.lfilter(
        [1 + k * a, mid, 1 - k * a], [1 + k / a, mid, 1 - k / a], y, axis=0
    ).astype("f")


def smooth_voice(y, cfg):
    sos = signal.butter(2, cfg["highpass"], fs=R, btype="highpass", output="sos")
    v = eq(signal.sosfilt(sos, y, axis=0), *cfg["eq"])
    step = R // 100
    z = np.pad(v, ((0, (-len(v)) % step), (0, 0))).reshape(-1, step * 2)
    a = gaussian_filter1d(maximum_filter1d(db(np.sqrt((z * z).mean(axis=1))), 10), 5)
    gain = np.clip((-20 - a) * 0.38, -3, 1.5) - np.clip((-a - 29) / 13, 0, 1) * 3.8
    v *= amp(np.interp(np.arange(len(v)) / step - 0.5, np.arange(len(a)), gain)).astype("f")[
        :, None
    ]
    return v


def limit(y, ceiling):
    step = n(0.003)
    z = np.pad(y, ((0, (-len(y)) % step), (0, 0))).reshape(-1, step * 2)
    peaks = maximum_filter1d(abs(z).max(axis=1), 15)
    g = np.minimum(0.0, ceiling - db(peaks))
    g = np.minimum(gaussian_filter1d(g, 2.2), gaussian_filter1d(g, 7))
    return (
        y
        * amp(np.interp(np.arange(len(y)) / step - 0.5, np.arange(len(g)), g)).astype("f")[:, None]
    )


def mix(p, run):
    cfg = p.style["audio"]
    work = run / "work"

    def levels(y):
        wavfile.write(work / "mix.wav", R, y.astype("f"))
        return measure(work / "mix.wav")

    v = np.zeros((n(p.duration), 2), "f")
    checks = []
    for clip in p.data["voice"]:
        part = pcm(p.media[clip["src"]], clip)
        checks.extend(edges(part, clip, cfg))
        fade(part, clip.get("fade", [0.006, 0.008]))
        shape(part, clip.get("curve"))
        start = n(clip["at"])
        v[start : start + len(part)] = part
    dump(run / "qc/edges.json", checks)
    alerts = [c for c in checks if c["alert"]]
    dump(run / "qc/cut-alerts.json", alerts)
    require(not alerts, "Audible cut detected. Check qc/cut-alerts.json and move the source edit.")
    v = smooth_voice(v, cfg)
    v *= amp(cfg["speech"] - levels(v)["lufs"])
    mus = np.zeros_like(v)
    for clip in p.data.get("music", []):
        part = pcm(p.media[clip["src"]], clip)
        fade(part, clip.get("fade", [0.4, 0.9]))
        shape(part, clip.get("curve"))
        k = n(clip["at"])
        mus[k : k + len(part)] += part
    if p.data.get("music"):
        mus = eq(mus, *cfg["bed_eq"])
        mus *= amp(cfg["bed"] - levels(mus)["lufs"])
    for name, y in [("voice", v), ("bed", mus)]:
        wavfile.write(work / (name + ".wav"), R, y)
    y = v + mus
    ceiling = cfg["ceiling"]
    for _ in range(5):
        z = limit(y, ceiling)
        report = levels(z)
        adjustment = cfg["target"] - report["lufs"]
        if abs(adjustment) <= 0.15 and report["true_peak"] <= -1.3:
            dump(run / "qc/mix.json", report)
            return report
        y *= amp(adjustment)
        ceiling -= max(0, report["true_peak"] + 1.45)
    raise ValueError("Insufficient headroom. Review the source and music balance.")
