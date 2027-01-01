"""Track a director-selected point on one short, unobscured take. Hide after loss."""

import math

import cv2
import numpy as np

from .paths import require


def features(frame, point):
    h, w = frame.shape
    x, y = np.rint(point).astype(int)
    mask = np.zeros_like(frame)
    cv2.circle(mask, (x, y), round(min(h, w) * 0.085), 255, -1)
    return cv2.goodFeaturesToTrack(frame, 50, 0.018, 4, mask=mask, blockSize=5)


def follow(frames, point):
    # Forward/backward optical flow with a robust local displacement estimate.
    it = iter(frames)
    first = next(it)
    h, w = first.shape
    origin = np.array(point, dtype=float) * [w, h]
    current = origin.copy()
    prev = first
    corners = features(first, current)
    size = round(min(h, w) * 0.05) // 2 * 2 + 1

    def patch(im, xy):
        return cv2.getRectSubPix(im, (size, size), tuple(map(float, xy)))

    initial = patch(first, current)
    minimum = max(6, int(0.30 * len(corners))) if corners is not None else 6
    found = corners is not None and len(corners) >= minimum
    yield [0.0, 0.0] if found else None
    for f in it:
        if not found:
            yield None
            continue
        opt = dict(winSize=(19, 19), maxLevel=2, minEigThreshold=0.00015)
        nxt, status, err = cv2.calcOpticalFlowPyrLK(prev, f, corners, None, **opt)
        back, valid, _ = cv2.calcOpticalFlowPyrLK(f, prev, nxt, None, **opt)
        good = (
            (status.ravel() == 1)
            & (valid.ravel() == 1)
            & (err.ravel() < 19)
            & (np.linalg.norm(back - corners, axis=2).ravel() < 0.95)
        )
        diffs = (nxt - corners).reshape(-1, 2)
        if good.sum() >= minimum:
            delta = np.median(diffs[good], axis=0)
            good &= np.linalg.norm(diffs - delta, axis=1) < 2.3
        if good.sum() < minimum:
            found = False
            yield None
            continue
        change = np.median(diffs[good], axis=0)
        current += change
        score = float(cv2.matchTemplate(patch(f, current), initial, cv2.TM_CCOEFF_NORMED)[0, 0])
        if (
            not np.isfinite(current).all()
            or np.linalg.norm(change) > min(h, w) * 0.065
            or np.linalg.norm(current - origin) > min(h, w) * 0.23
            or score < 0.46
            or not np.isfinite(score)
        ):
            found = False
            yield None
            continue
        prev = f
        corners = nxt[good].copy()
        yield [round(float(x), 6) for x in ((current - origin) / [w, h])]


def offsets(p, spec):
    from .picture import shot_frames

    fps = p.canvas.fps
    a, b = [math.ceil(x * fps - 1e-6) for x in spec["span"]]
    require(
        1 <= b - a <= fps * 6
        and "end_point" not in spec
        and spec["kind"] in ("arrow", "mist", "ring", "guide", "line"),
        "跟踪只用于单个短镜头，手动终点与自动跟踪二选一",
    )
    shot = next(
        (s for s in p.shots if s["at"] <= a / fps + 1e-6 and s["end"] >= b / fps - 1e-6), None
    )
    require(
        shot and "src" in shot and shot["at"] + shot.get("dissolve", 0) <= a / fps + 1e-6,
        "请把标注移到转场之后，跨镜头时分别取点",
    )
    frames = shot_frames(p, shot, a - round(shot["at"] * fps), b - a, 3)
    path = list(follow((cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in frames), spec["point"]))
    require(len(path) == b - a, "跟踪帧不完整")
    return path
