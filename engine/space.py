"""Conservative local estimates. Refuse before allocating a large intermediate."""

import shutil
from pathlib import Path

from .paths import require

MIB = 1024**2


def check(path, estimate, stage):
    root = Path(path).resolve()
    while not root.exists():
        root = root.parent
    available = shutil.disk_usage(root).free
    needed = int(estimate) + 384 * MIB
    require(
        available >= needed,
        f"{stage}预计需 {needed / MIB:.0f} MiB，当前可用 {available / MIB:.0f} MiB。请改用空间充足的本地目录，保留原件。",
    )
    return dict(estimated_bytes=needed, available_bytes=available)


def render_space(project):
    # Two delivery bitrates, working audio, QC sheets, ZIP copies and headers.
    seconds = project.duration
    payload = seconds * (13_000_000 + 2_500_000 * project.practice)
    plates = (
        len(project.data.get("cards", [])) * 32 + len(project.data.get("boards", {})) * 10
    ) * MIB
    return check(project.base, payload + plates, "渲染")


def hdr_space(folder, duration, path):
    return check(
        folder, max(float(duration or 0) * 18_000_000, Path(path).stat().st_size * 2), "HDR 转换"
    )
