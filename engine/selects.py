"""Source-based edit decisions. Positions in this file always refer to original takes."""

import math
from datetime import datetime, timezone

import numpy as np
from scipy.io import wavfile

from .paths import external, read, require, sha, within
from .preferences import atomic, locked


def pauses(path, rows, fps):
    """Propose only measured quiet handles. A silent gesture is still a gesture."""
    sr, wave = wavfile.read(path, mmap=True)
    if len(wave) < sr * 0.3 or wave.dtype != np.int16:
        return []
    w = round(sr * 0.01)
    results = []
    for left, right in zip(rows, rows[1:]):
        start, stop = left["stop"], right["start"]
        if stop - start < 0.48:
            continue
        candidates = []
        for tick in range(
            math.ceil((start + 0.1) * fps), math.floor((stop - 0.1) * fps) + 1
        ):
            center = round(sr * tick / fps)
            pts = wave[center - w : center + w]
            if len(pts) != w * 2:
                continue
            # Leave a margin to the full-resolution, per-edge QC.
            if np.max(
                np.mean((pts.astype(float).reshape(2, -1) / 32768) ** 2, axis=1)
            ) < 10 ** (-39 / 10):
                candidates.append(tick)
        if candidates and (candidates[-1] - candidates[0]) / fps > 0.2:
            results.append(
                {
                    "between": [start, stop],
                    "out": candidates[0] / fps,
                    "in": candidates[-1] / fps,
                    "inspect": "先看动作、气口、情绪，再决定是否缩短",
                }
            )
    return results


def leads(rows):
    """Point directly to spoken teaching evidence instead of inventing card copy."""
    hints = []
    for i, item in enumerate(rows):
        tags = set(item["signals"])
        if not tags.intersection({"拆错", "适用", "边界", "自测", "原因"}):
            continue
        context = rows[max(i - 1, 0) : i + 2]
        hints.append(
            {
                "id": item["id"],
                "steps": item["steps"],
                "signals": item["signals"],
                "look": [context[0]["start"], context[-1]["stop"]],
                "quote": item["quote"],
            }
        )
    return hints


def assemble(data, index, transcripts, plan):
    """Compile selected clips and synchronise cuts, output cues and suggested navigation."""
    from .director import captions, guess_kind, suggest

    require(
        isinstance(plan, dict)
        and plan.get("takes")
        and str(plan.get("title", "")).strip(),
        "需要标题和选段",
    )
    first = index[plan["takes"][0]["src"]]["canvas"]
    fps = first["fps"]
    doc = {
        k: v
        for k, v in data.items()
        if k in ("schema", "profile", "author", "media", "style_overrides")
    }
    doc.update(
        aspect=first["aspect"],
        fps=fps,
        rough_cut=True,
        timing="output",
        title=plan["title"],
        end_fade=0,
        shots=[],
        voice=[],
        cues=[],
        steps=[],
        layers=[],
        boards={},
        cards=[],
        chapters=[],
        music=[],
        actions=[],
    )
    total = 0
    for i, take in enumerate(plan["takes"], 1):
        camera = take["src"]
        sound = take.get("voice", camera)
        require(
            camera in data["media"] and sound in transcripts and camera in index,
            "需先核对机位与转写",
        )
        require(
            index[camera]["canvas"]["aspect"] == first["aspect"], "横竖混用需逐镜构图"
        )
        require(sound == camera or "voice_start" in take, "独立旁白需明确原声入点")
        start, end = [round(take[k] * fps) for k in ("start", "stop")]
        count = end - start
        require(
            0 <= start < end and end / fps <= float(index[camera]["seconds"]) + 0.001,
            "画面选段越界",
        )
        left = round(take.get("voice_start", start / fps) * fps)
        a, b = left / fps, (left + count) / fps
        require(a >= 0 and b <= float(index[sound]["seconds"]) + 0.001, "原声选段越界")
        cid = f"take{i:03}"
        shot = dict(src=camera, start=start / fps, stop=end / fps)
        for key in ("focus", "zoom", "push"):
            if key in take:
                shot[key] = take[key]
        doc["shots"].append(shot)
        doc["voice"].append(dict(src=sound, id=cid, start=a, stop=b, at=total / fps))
        rows = [r for r in transcripts[sound] if r["start"] < b and r["stop"] > a]
        from .meaning import trim_row

        rows = [trim_row(r, a, b, i) for r in rows]
        doc["cues"].extend(dict(c, clip=cid) for c in captions(rows, a, b, fps))
        if take.get("step"):
            doc["steps"].append(dict(at=total / fps, label=take["step"]))
        if "actions" in take:
            for mark in take["actions"]:
                require(
                    start / fps <= mark["start"] < mark["stop"] <= end / fps
                    and mark["label"].strip(),
                    "手法边界必须完整保留",
                )
                doc["actions"].append(
                    dict(
                        src=camera,
                        label=mark["label"],
                        start=mark["start"],
                        stop=mark["stop"],
                    )
                )
        else:
            for row in suggest(rows):
                if row["inspect_motion"]:
                    doc["actions"].append(
                        dict(
                            src=camera,
                            origin="suggested",
                            label="/".join(row["steps"] or ["操作"]),
                            start=max(row["start"] - a - 0.35, 0) + start / fps,
                            stop=min(row["stop"] - a + 0.45, count / fps) + start / fps,
                        )
                    )
        total += count
    require(doc["cues"], "没有有效对白")
    doc["kind"] = plan.get("kind") or guess_kind(
        "".join(r["text"] for r in doc["cues"])
    )
    require(doc["kind"] in ("tutorial", "talk", "course"), "请核对片种")
    doc["demonstration"] = bool(doc["actions"])
    require(
        doc["demonstration"] or doc["kind"] == "talk", "请核实触肤至离手并补入动作时间"
    )
    return doc


def conform(base, apply=False):
    folder = external(base)
    inventory = read(within(folder, "notes/intake.json"))
    report = read(within(folder, "notes/direction.json"))
    plan = read(within(folder, "notes/selects.json"))
    config = within(folder, "project.json")
    original = read(config)
    index = {x["id"]: x for x in inventory["files"]}
    rows = {}
    for key, rec in report["transcripts"].items():
        path = within(folder, rec["draft"])
        require(sha(path) == rec["hash"], "转写已更新，请重新生成选段依据")
        rows[key] = read(path)
    result = assemble(original, index, rows, plan)
    with locked(folder):
        target = within(folder, "notes/selected.json")
        atomic(target, result)
        if apply:
            require(read(config) == original, "工程正在变化")
            blank = read(within(folder, "notes/blank.json"))
            previous = within(folder, "notes/assembly.json")
            require(
                original == blank or previous.is_file() and original == read(previous),
                "已编辑的工程已保护，请比较 notes/selected.json",
            )
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
            atomic(within(folder, f"notes/before-selects-{stamp}.json"), original)
            atomic(config, result)
    print("Selected takes", len(result["shots"]), target)
