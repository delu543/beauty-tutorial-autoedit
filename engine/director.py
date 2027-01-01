"""Build an evidence-backed first assembly. Keep uncertain decisions visible."""

import math
import re
from copy import deepcopy

from . import meaning, motion
from .ingest import inspect
from .paths import ROOT, external, read, require, sha, within
from .preferences import atomic, locked
from .selects import leads, pauses

WORDS = read(ROOT / "assets/beauty-words.json")


def topics(text, table):
    return [
        k for k, values in WORDS[table].items() if any(term in text for term in values)
    ]


def guess_kind(text):
    if re.search("给模特|这节课|上节课|课后|作业|本节课|跟练课|学员实操", text):
        return "course"
    if re.search(
        "跟我(?:画|化|学|做|一起)|画法|画一遍|教程|实操|怎么[画化]|教大家|看我示范|边画边|先按再|示范一下",
        text,
    ):
        return "tutorial"
    # A judgement about the value of a technique is not evidence that this is a product review.
    several = (
        len(topics(text, "steps")) >= 3 and len(meaning.GESTURE.findall(text)) >= 3
    )
    process = re.search(
        r"先.{1,20}再|接下来|最后.{0,8}[画化贴涂扫]|第一步|整脸|全妆|日常妆|通勤妆|[快淡裸]妆",
        text,
    )
    if several and process:
        return "tutorial"
    if re.search(
        r"好物|空瓶|回购|测评|爱用|推荐给|使用感|使用心得|用完了|用了.{0,6}[周月年天]|优点.{0,30}缺点|值得买|(?:这[款瓶支盘个块]|产品).{0,10}性价比",
        text,
    ):
        return "talk"
    return "tutorial"


def captions(rows, start, end, fps):
    """Respect model word boundaries. Long or fast clauses stay flagged in the review."""
    out = []
    cursor = math.ceil(start * fps - 1e-6)
    for row in rows:
        text = meaning.normalize_spacing(row["text"])
        if not text:
            continue
        lo = max(cursor, round(row["start"] * fps))
        hi = min(math.floor(end * fps + 1e-6), round(row["stop"] * fps))
        if hi <= lo:
            continue
        terms = WORDS["prompt"].split("。")[1].split("、") + [
            "宽眼距",
            "窄眼距",
            "双眼皮",
            "颧骨外扩",
            "睫毛根部",
        ]
        chunks = list(meaning.split(text, terms))
        if hi - lo < len(chunks):
            chunks = [text]
        tokens = row.get("words", [])
        pos = 0
        edges = {}
        for left, right, word in tokens:
            pos += len("".join(word.split()))
            edges[pos] = round(right * fps)
        pos = 0
        piece = lo
        for i, part in enumerate(chunks):
            pos += len("".join(part.split()))
            ideal = edges.get(
                pos, lo + round((hi - lo) * pos / len("".join(text.split())))
            )
            stop = (
                hi
                if i == len(chunks) - 1
                else min(hi - (len(chunks) - i - 1), max(piece + 1, ideal))
            )
            out.append(
                dict(clip="original", start=piece / fps, stop=stop / fps, text=part)
            )
            piece = stop
        cursor = hi
    return out


def suggest(rows):
    candidates = []
    previous = 0
    for i, row in enumerate(rows):
        text = row["text"]
        reasons = topics(text, "signals")
        steps = topics(text, "steps")
        candidates.append(
            dict(
                id=i + 1,
                start=row["start"],
                stop=row["stop"],
                quote=text,
                pause_before=round(max(0, row["start"] - previous), 3),
                signals=reasons,
                steps=steps,
                inspect_motion=bool(
                    meaning.GESTURE.search(text)
                    or steps
                    or re.search("涂|刷|贴|抬|扫|压|抹|点在|晕开|画|松手|落笔", text)
                ),
                protect=bool(
                    steps
                    or reasons
                    or meaning.salient(text)
                    or meaning.GESTURE.search(text)
                ),
                decision="待对原声和动作",
            )
        )
        previous = row["stop"]
    return candidates


def scaffold(d, camera, sound, duration, rows, kind, title):
    """Original-speed conservative rough cut, never move someone's words onto a different take."""
    result = deepcopy(d)
    fps = result["fps"]
    stop = math.floor(duration * fps + 1e-6) / fps
    text = "".join(r["text"] for r in rows)
    kind = guess_kind(text) if kind == "auto" else kind
    require(stop >= 0.6 and rows, "没有足够的可辨人声，请核对声轨")
    suggestions = suggest(rows)
    cues = captions(rows, 0, stop, fps)
    require(cues, "请核对人声起止和时钟")
    result.update(
        kind=kind,
        title=title
        or {"tutorial": "日常妆容", "talk": "使用心得", "course": "示范课"}[kind],
        timing="output",
        shots=[dict(src=camera, start=0, stop=stop)],
        voice=[dict(id="original", src=sound, start=0, stop=stop, at=0)],
        cues=cues,
        end_fade=0,
        rough_cut=True,
    )
    actions = []
    # These protect possible demonstrations against accidental retiming. They are not verified gestures.
    for item in suggestions:
        a = max(item["start"] - 0.35, 0)
        b = min(item["stop"] + 0.45, stop)
        if not item["inspect_motion"] or b - a < 0.28:
            continue
        if (
            actions
            and a < actions[-1]["stop"]
            and actions[-1]["label"] == "/".join(item["steps"] or ["操作"])
        ):
            actions[-1]["stop"] = b
        else:
            actions.append(
                dict(
                    origin="suggested",
                    src=camera,
                    label="/".join(item["steps"] or ["操作"]),
                    start=a,
                    stop=b,
                )
            )
    if kind != "talk" and not actions:
        actions = [
            dict(origin="suggested", src=camera, start=0, stop=stop, label="待逐笔定位")
        ]
    result.update(actions=actions, demonstration=bool(actions))
    if kind != "talk":
        steps = []
        example_until = -1
        for r in suggestions:
            if re.search(
                "反例|举个错|扮丑|学员.{0,8}(最|上课前)|常见的错|误区|这样就错|错误示范|模仿的是",
                r["quote"],
            ):
                example_until = r["start"] + 40
            if re.search(
                "现在开始|正式开始|正确做|接下来我们|换另一|我会这样|现在来|看另一边|第一步|选对内容|回到正题|先从.{0,5}开始",
                r["quote"],
            ):
                example_until = -1
            if r["start"] < example_until or (
                "拆错" in r["signals"] and "适用" not in r["signals"]
            ):
                continue
            if not r["steps"] or r["start"] >= stop - 1.5:
                continue
            label = r["steps"][0]
            # A landmark can explain the current step. A recap is not a new technique.
            if label == "轮廓" and not re.search("修容|鼻影|阴影|轮廓", r["quote"]):
                continue
            if kind == "tutorial" and any(x["label"] == label for x in steps):
                continue
            if not steps or (
                label != steps[-1]["label"] and r["start"] - steps[-1]["at"] > 6
            ):
                steps.append(dict(label=label, at=r["start"]))
        result["steps"] = steps
    return result


def analyze(
    base, kind="auto", camera=None, voice=None, title="", apply=False, model=None
):
    folder = external(base)
    inventory = read(within(folder, "notes/intake.json"))
    config = within(folder, "project.json")
    original = read(config)
    blank = within(folder, "notes/blank.json")
    if not blank.exists() and not any(
        original.get(k)
        for k in (
            "shots",
            "voice",
            "cues",
            "actions",
            "layers",
            "music",
            "steps",
            "boards",
            "cards",
            "chapters",
            "title",
            "hero",
            "delivery",
            "protect",
        )
    ):
        atomic(blank, original)
    files = inventory["files"]
    candidates = [
        r
        for r in files
        if "参考" not in r["role_hint"] and r.get("canvas") and not r.get("warning")
    ]
    selected = camera or inventory.get("primary")
    index = {x["id"]: x for x in files}
    if selected is None and camera is None:
        report = dict(
            camera=None,
            sound=None,
            alternatives=[],
            materials=[
                dict(id=item["id"], role=item["role_hint"], name=item["original"])
                for item in files
            ],
            transcripts={},
            notes=[],
            assembly_available=False,
            stops=["未找到可用原片。核对无法解码或参考候选，确认后以 --camera 指定"],
        )
        atomic(within(folder, "notes/direction.json"), report)
        print("Director evidence", report["stops"])
        return report
    require(selected in index and index[selected].get("canvas"), "请核对主机位 ID")
    primary = index[selected]
    media = original["media"]
    require(selected in media, "主机位不可解码")

    def audio(x):
        return any(t["codec_type"] == "audio" for t in x.get("tracks", []))

    narrations = [
        r
        for r in files
        if r["kind"] == "audio" and "声音" in r["role_hint"] and audio(r)
    ]
    source = voice or (
        selected
        if audio(primary)
        else narrations[0]["id"]
        if len(narrations) == 1
        else None
    )
    report = dict(
        camera=selected,
        sound=source,
        alternatives=[],
        materials=[],
        transcripts={},
        notes=[],
        stops=[],
    )
    report["cameras"] = {}
    for f in files:
        rows = []
        key = f["id"]
        if (
            f.get("warning")
            or f["kind"] in ("note", "image")
            or "参考" in f["role_hint"]
        ):
            report["materials"].append(
                dict(id=key, role=f["role_hint"], name=f["original"], status="待核对")
            )
        if key not in media or (
            key not in (selected, source) and f not in candidates + narrations
        ):
            continue
        if f["kind"] in ("video", "audio"):
            inspected = inspect(folder, media[key])
        if f["kind"] == "video":
            if key != selected:
                report["alternatives"].append(key)
        if audio(f) and (
            key == source or f in narrations or (voice is None and f in candidates)
        ):
            saved = inspect(folder, media[key], True, model)
            rows = read(saved / "draft.json")
            signals = suggest(rows)
            report["transcripts"][key] = dict(
                practice_sources=leads(signals),
                quiet_handles=pauses(
                    inspected / "listen.wav", rows, primary["canvas"]["fps"]
                ),
                draft=str((saved / "draft.json").relative_to(folder)),
                hash=sha(saved / "draft.json"),
                moments=signals,
                listen=read(saved / "listen-again.json"),
            )
        if f["kind"] == "video":
            trace = inspected / "motion.json"
            if trace.is_file():
                scan = read(trace)
                report["cameras"][key] = motion.camera(
                    scan, rows, float(f.get("seconds") or scan["samples"] / scan["hz"])
                )
                for quiet in (
                    report["transcripts"].get(key, {}).get("quiet_handles", [])
                ):
                    quiet["movement"] = bool(
                        motion.overlaps(scan["events"], *quiet["between"])
                    )
                    if quiet["movement"]:
                        quiet["inspect"] = (
                            "画面有运动。严禁按静音直接剪，先逐笔登记或说明所见。"
                        )
    from .atlas import recommend

    primary_words = "".join(
        m["quote"] for m in report["transcripts"].get(source, {}).get("moments", [])
    )
    report["kind"] = guess_kind(primary_words) if kind == "auto" else kind
    report["study"] = recommend(primary_words, report["kind"])
    draft = within(folder, "notes/direction.json")
    if source not in report["transcripts"]:
        report["stops"].append("需指定有效旁白 --voice")
    if not camera and (len(candidates) != 1 or inventory.get("confirm_camera")):
        report["stops"].append("请核对多机位后指定 --camera。仅凭时长不能确定主片")
    if source != selected:
        report["stops"].append(
            "独立旁白和相机需要匹配时间。分别按原始时钟取段，不能假定同步"
        )
    if not voice and audio(primary) and narrations:
        report["stops"].append("另有音轨，先听辨再用 --voice 指定同期声或单独匹配")
    if source in report["transcripts"] and not report["transcripts"][source]["moments"]:
        report["stops"].append("未检出有效中文对白，请回听原声")
    report["assembly_available"] = not report["stops"]
    atomic(draft, report)
    if not report["stops"]:
        rows = read(within(folder, report["transcripts"][source]["draft"]))
        clean = {
            k: v
            for k, v in original.items()
            if k
            in (
                "schema",
                "profile",
                "media",
                "author",
                "fps",
                "aspect",
                "style_overrides",
            )
        }
        clean.update({k: primary["canvas"][k] for k in ("aspect", "fps")})
        clean.update(boards={}, layers=[], music=[], cards=[], chapters=[])
        limits = [float(primary["seconds"])]
        for track in primary["tracks"]:
            if track.get("codec_type") in ("audio", "video") and track.get(
                "duration"
            ) not in (
                None,
                "N/A",
            ):
                limits.append(float(track["duration"]))
        proposal = scaffold(clean, selected, source, min(limits), rows, kind, title)
        atomic(within(folder, "notes/assembly.json"), proposal)
        if apply and original != proposal:
            with locked(folder):
                require(read(config) == original, "工程已更新，保留当前配置")
                require(
                    not any(
                        original.get(k)
                        for k in (
                            "shots",
                            "voice",
                            "actions",
                            "cues",
                            "layers",
                            "music",
                            "cards",
                            "chapters",
                            "boards",
                            "steps",
                            "title",
                            "hero",
                            "delivery",
                            "protect",
                        )
                    ),
                    "已有剪辑未覆盖，请对照 notes/assembly.json",
                )
                atomic(within(folder, "notes/before-assembly.json"), original)
                atomic(config, proposal)
    print(
        "Director evidence",
        draft,
        report["stops"] or "已生成待审粗剪，逐项核对后再交付",
    )
    return report
