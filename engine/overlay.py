"""Integer straight-alpha, identical with or without a compiler."""

import ctypes as c
import os

import numpy as np

from .paths import NATIVE, ROOT, require, sha

source = ROOT / "engine/native/叠印.c"
native = None
if NATIVE.exists() and not os.environ.get("BEAUTY_NUMPY"):
    try:
        if NATIVE.with_suffix(".sha256").read_text().strip() == sha(source):
            native = c.CDLL(str(NATIVE)).over
            native.argtypes = [
                c.c_void_p,
                c.c_int,
                c.c_int,
                c.c_int,
                c.c_void_p,
                c.c_int,
                c.c_int,
                c.c_int,
                c.c_int,
            ]
            native.restype = None
    except (OSError, AttributeError):
        native = None


def blend(dst, pixel, x, y, opacity=1.0, fallback=False):
    require(
        dst.ndim == 3
        and dst.shape[2] == 3
        and dst.dtype == np.uint8
        and dst.flags.c_contiguous
        and dst.flags.writeable
        and dst.strides[0] * len(dst) < 2**31,
        "Unsafe RGB buffer",
    )
    layer = np.ascontiguousarray(pixel, dtype=np.uint8)
    require(layer.ndim == 3 and layer.shape[2] == 4 and 0 <= opacity <= 1, "Invalid overlay")
    h, w = layer.shape[:2]
    require(
        isinstance(x, int)
        and isinstance(y, int)
        and 0 <= x <= dst.shape[1] - w
        and 0 <= y <= dst.shape[0] - h,
        f"Layer exceeds raster: {x} {y} {w} {h}",
    )
    level = round(255 * opacity)
    if not level:
        return
    if native is not None and not fallback:
        native(dst.ctypes.data, dst.strides[0], x, y, layer.ctypes.data, w, h, w, level)
        return
    for j in range(0, h, 128):
        slab = layer[j : j + 128].astype("uint16")
        a = (slab[:, :, 3:] * level + 127) // 255
        rgb = dst[y + j : y + j + len(slab), x : x + w]
        rgb[:] = (rgb * (255 - a) + slab[:, :, :3] * a + 127) // 255
