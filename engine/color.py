"""Local BT.709 intermediates. No tone mapping of already SDR sources."""

import hashlib
import subprocess as sp
from functools import lru_cache
from tempfile import TemporaryDirectory

from .paths import cmd, dump, probe, read, require, sha, within
from .preferences import atomic, locked

HLG = "arib-std-b67"
PQ = "smpte2084"


def classify(track):
    transfer = track.get("color_transfer")
    dv = next(
        (
            v
            for v in track.get("side_data_list", [])
            if "dv_profile" in v or "dovi" in v.get("side_data_type", "").lower()
        ),
        None,
    )
    if dv is not None or track.get("codec_tag_string") in ("dvhe", "dvh1"):
        require(
            dv
            and dv.get("dv_profile") == 8
            and dv.get("dv_bl_signal_compatibility_id") == 4
            and dv.get("bl_present_flag", 1) == 1
            and transfer == HLG,
            "Dolby Vision base layer not verified. Keep original and obtain an SDR export.",
        )
        return "dv8.4-hlg"
    if transfer == HLG:
        return "hlg"
    if transfer == PQ:
        return "pq"
    require(
        not (
            (track.get("color_primaries") == "bt2020" or track.get("color_space") == "bt2020nc")
            and transfer in (None, "unknown")
        ),
        "Ambiguous wide-gamut footage. Confirm transfer function first.",
    )
    return "sdr"


def conversion(track):
    kind = classify(track)
    require(kind != "sdr", "SDR input must bypass HDR processing")
    primary = track.get("color_primaries", "bt2020")
    matrix = track.get("color_space", "bt2020nc")
    require(primary == "bt2020" and matrix == "bt2020nc", "Check conflicting HDR gamut tags")
    levels = "full" if track.get("color_range") == "pc" else "limited"
    peak = 100 if track["color_transfer"] == PQ else 10
    # Explicit Y'CbCr -> float linear RGB -> display-referred SDR, then dither once.
    return (
        f"zscale=pin=bt2020:min=bt2020nc:tin={track['color_transfer']}:rin={levels}:p=bt2020:t=linear:npl=100,"
        f"format=gbrpf32le,zscale=p=bt709,tonemap=mobius:param=0.3:desat=2:peak={peak},"
        "zscale=t=bt709:p=bt709:m=bt709:r=limited:dither=error_diffusion,format=yuv420p"
    )


@lru_cache(maxsize=1)
def capabilities():
    filters = cmd("ffmpeg", "-hide_banner", "-filters", capture=True, text=True, stderr=sp.DEVNULL)
    require(
        all(" " + k + " " in filters for k in ("zscale", "tonemap")),
        "HDR needs FFmpeg with zscale and tonemap. Run scripts/setup.sh or provide a full build.",
    )
    return cmd("ffmpeg", "-version", capture=True, text=True).splitlines()[0]


def exercise():
    capabilities()
    graph = conversion({"color_transfer": HLG})
    cmd(
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-f",
        "lavfi",
        "-i",
        "color=s=64x64,format=yuv420p10le",
        "-frames:v",
        "1",
        "-vf",
        graph,
        "-f",
        "null",
        "-",
        stderr=sp.PIPE,
    )
    return "HDR to BT.709"


def signature(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def prepare(project, path, track, quick=False):
    kind = classify(track)
    if kind == "sdr":
        return path, None
    vf = conversion(track)
    version = capabilities()
    spec = "|".join([kind, vf, version, "x264-crf12-pts-v1"])
    index = within(
        project, "notes/sdr/" + hashlib.sha256((str(path) + spec).encode()).hexdigest() + ".json"
    )
    stamp = signature(path)
    if quick and index.is_file():
        entry = read(index)
        cached = within(project, entry["video"])
        if stamp == entry["original"] and cached.is_file() and signature(cached) == entry["stat"]:
            return cached, entry["record"]
    source = sha(path)
    recipe = source + "|" + spec

    def save(file, record):
        require(signature(path) == stamp, "Source changed while preparing SDR")
        atomic(
            index,
            dict(
                video=str(file.relative_to(project)),
                original=stamp,
                stat=signature(file),
                record=record,
            ),
        )
        return file, record

    folder = within(project, "notes/sdr/" + hashlib.sha256(recipe.encode()).hexdigest())
    with locked(folder):
        video = within(folder, "bt709.mp4")
        report = within(folder, "conversion.json")
        if report.exists() and video.is_file():
            info = read(report)
            if info["source"] == source and info["filter"] == vf and info["sha256"] == sha(video):
                return save(video, info)
        from .space import hdr_space

        hdr_space(folder, track.get("duration"), path)
        with TemporaryDirectory(dir=folder) as scratch:
            from pathlib import Path

            ready = Path(scratch) / "picture.mp4"
            cmd(
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-xerror",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                path,
                "-map",
                "0:v:0",
                "-an",
                "-sn",
                "-dn",
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-filter_threads",
                "3",
                "-vf",
                vf,
                "-fps_mode",
                "passthrough",
                "-enc_time_base:v",
                "-1",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "12",
                "-threads",
                "4",
                "-colorspace",
                "bt709",
                "-color_trc",
                "bt709",
                "-color_primaries",
                "bt709",
                "-color_range",
                "tv",
                "-movflags",
                "+write_colr",
                ready,
            )
            v = probe(ready)["streams"][0]
            require(
                all(
                    v.get(x) == "bt709"
                    for x in ("color_space", "color_transfer", "color_primaries")
                )
                and v["color_range"] == "tv"
                and classify(v) == "sdr",
                "Check HDR conversion tags",
            )
            if "duration" in track:
                require(
                    abs(float(track["duration"]) - float(v["duration"])) < 0.04,
                    "HDR timestamp drift",
                )
            info = dict(
                kind=kind,
                source=source,
                filter=vf,
                sha256=sha(ready),
                target="BT.709 limited",
                dynamic_metadata_applied=False,
                skin_review="manual",
                tool=capabilities(),
            )
            dump(ready.with_suffix(".json"), info)
            ready.replace(video)
            ready.with_suffix(".json").replace(report)
            return save(video, info)
