import os
import subprocess as sp
from functools import lru_cache

from .paths import FPS, require

COLOR = [
    "-pix_fmt",
    "yuv420p",
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
    "-color_range",
    "tv",
]
TAG = [
    "-bsf:v",
    "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0",
    "-movflags",
    "+faststart+write_colr",
]


def options(name, width, fps=FPS):
    rate = "25M" if width == 3840 else "6800k"
    tune = (
        ["-allow_sw", "0", "-b:v", rate, "-maxrate", "36M" if width == 3840 else "10M"]
        if name == "h264_videotoolbox"
        else ["-crf", "16", "-preset", "medium", "-threads", "4"]
    )
    return ["-c:v", name, "-profile:v", "high", "-g", str(2 * fps), *tune, *COLOR]


@lru_cache(maxsize=4)
def choose(width, requested="auto", fps=FPS, vertical=False):
    w, h = (width * 9 // 16, width) if vertical else (width, width * 9 // 16)
    requested = os.getenv("BEAUTY_ENCODER", requested)
    require(requested in ("auto", "libx264", "h264_videotoolbox"), "Unsupported encoder")
    for name in ("h264_videotoolbox", "libx264"):
        if name != "libx264" and requested == "libx264":
            continue
        p = sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                f"color=s={w}x{h}:r={fps}",
                "-frames:v",
                "2",
                *options(name, width, fps),
                "-f",
                "null",
                "-",
            ],
            stderr=sp.PIPE,
        )
        if not p.returncode:
            return name
    raise RuntimeError("Need FFmpeg with libx264 support. Re-run setup or update PATH.")
