"""Read-only review of protected actions, including transition-only retiming.

Usage: python3 tools/check_actions.py edit.json actions.json
edit.json: {"fps":30,"cuts":[{"src":"host","start":1,"stop":9}]}
actions.json: [{"src":"host","start":2,"stop":6,"label":"取粉到抬手"}]

Both use source seconds, [start, stop). Cuts are in output order. For an
independent picture edit, supply picture cuts, not the speech edit. Each cut receives round(duration * fps) frames. A match means the
selected source interval survives contiguously at least once. This cannot
assess visual occlusion, compositing, intelligibility or color.
"""

import argparse
import json
import math
import sys
from pathlib import Path

EPS = 1e-7


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def span(item):
    src, start, stop = item["src"], item["start"], item["stop"]
    if not (
        isinstance(src, str)
        and src.strip()
        and number(start)
        and number(stop)
        and 0 <= start < stop
    ):
        raise ValueError("需提供素材编号和有效的原片起止秒数")
    return src, start, stop


def audit(plan, actions):
    fps = plan["fps"]
    if not number(fps) or fps <= 0 or not plan["cuts"]:
        raise ValueError("缺少有效帧率或画面剪辑段")
    if not isinstance(actions, list) or not actions:
        raise ValueError("未标记动作，不可判断是否完整")
    runs, cursor = [], 0
    for i, cut in enumerate(plan["cuts"]):
        src, a, b = span(cut)
        frames = round((b - a) * fps)
        if "output_frames" in cut:
            ticks = cut["output_frames"]
            if type(ticks) is not int or abs(ticks - (b - a) * fps) > 1 + EPS:
                raise ValueError("Bad output frame count")
            frames = ticks
        speed = cut.get("speed", 1)
        if speed != 1:
            if (
                not number(speed)
                or not 1.25 <= speed <= 1.8
                or cut.get("role") != "transition"
                or cut.get("reverse")
                or round(frames / speed) < 1
            ):
                raise ValueError("Only non-teaching transitions may be accelerated")
            for mark in actions:
                k, lo, hi = span(mark)
                if src == k and lo < b and hi > a:
                    raise ValueError("Protected action intersects a speed change")
            cursor += round(frames / speed)
            continue
        if frames < 1 or cut.get("reverse"):
            raise ValueError(f"第 {i + 1} 段不足一帧或使用变速、倒放，需另行核查")
        out = cursor / fps
        end = min(b, a + frames / fps)
        # Merge adjacent cuts only if source and output clocks both meet.
        if (
            runs
            and runs[-1]["src"] == src
            and abs(runs[-1]["b"] - a) < EPS
            and abs(runs[-1]["out"] + a - runs[-1]["a"] - out) < EPS
        ):
            runs[-1]["b"] = end
        else:
            runs.append(dict(src=src, a=a, b=end, out=out))
        cursor += frames

    report = []
    for mark in actions:
        src, a, b = span(mark)
        hits, parts = [], []
        for run in runs:
            if run["src"] != src:
                continue
            lo, hi = max(a, run["a"]), min(b, run["b"])
            if hi <= lo:
                continue
            out = run["out"] + lo - run["a"]
            loc = [round(out, 6), round(out + hi - lo, 6)]
            if lo <= a + EPS and hi >= b - EPS:
                hits.append(loc)
            else:
                parts.append(dict(source=[lo, hi], output=loc))
        status = "continuous" if hits else ("interrupted" if parts else "missing")
        report.append(
            dict(
                label=mark["label"],
                src=src,
                source=[a, b],
                status=status,
                full=hits,
                partial=parts,
            )
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="检查已标动作在原速画面剪辑表中是否至少连续保留一次"
    )
    parser.add_argument("edit", type=Path)
    parser.add_argument("actions", type=Path)
    args = parser.parse_args()
    try:
        results = audit(
            json.loads(args.edit.read_text(encoding="utf-8")),
            json.loads(args.actions.read_text(encoding="utf-8")),
        )
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(int(any(item["status"] != "continuous" for item in results)))
