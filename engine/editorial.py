"""Source-linked, fail-closed editorial handoff. A media check is never a sign-off."""

import re
from difflib import SequenceMatcher

from .director import WORDS, topics
from .paths import read, require, sha, within


def norm(x):
    return re.sub(r"[\W_]+", "", x.casefold())


def cue_issues(text, reference):
    a, b = norm(text), norm(reference)
    codes = []
    if not b or (a not in b and SequenceMatcher(None, a, b, autojunk=False).ratio() < 0.52):
        codes.append("对白不匹配")
    if set(re.findall("不能|不适合|不要|不用|不建议|别|没法|避免", a)) != set(
        re.findall("不能|不适合|不要|不用|不建议|别|没法|避免", b)
    ):
        codes.append("核对否定与适用条件")
    if re.findall(r"\d+(?:\.\d+)?", text) != re.findall(r"\d+(?:\.\d+)?", reference):
        codes.append("核对用量或色号")
    if any(x in a or x in b for x in WORDS["hear_again"]):
        codes.append("美妆同音词")
    return codes


def transcript(p, key):
    src = p.media[key]
    folder = within(p.base, "notes/" + src.stem + "-speech")
    receipt = folder / "analysis.json"
    draft = folder / "draft.json"
    if not receipt.is_file() or not draft.is_file():
        return None
    record = read(receipt)
    if record["recipe"]["input"] != sha(src) or record["outputs"].get("draft.json") != sha(draft):
        return None
    return read(draft)


def reference(rows, a, b):
    text = []
    for r in rows:
        if r["stop"] <= a or r["start"] >= b:
            continue
        if r.get("words"):
            text.extend(x[2] for x in r["words"] if a - 0.025 <= (x[0] + x[1]) / 2 < b + 0.025)
        else:
            text.append(r["text"])
    return "".join(text)


def report(p):
    data = p.data
    tasks = []

    def flag(topic, **k):
        tasks.append(dict(id=f"Q{len(tasks) + 1:04d}", issue=topic, **k))

    voices = {s["id"]: s for s in data["voice"]}
    sources = {s["src"] for s in data["voice"]}
    drafts = {key: transcript(p, key) for key in sorted(sources)}
    for key, rows in drafts.items():
        if not rows:
            flag("无可核对的本地转写，请逐句听原声", source=key)
        for r in rows or []:
            used = any(
                c["src"] == key and c["start"] < r["stop"] and c["stop"] > r["start"]
                for c in voices.values()
            )
            tags = topics(r["text"], "signals")
            if used:
                if r.get("uncertain") or r.get("no_speech", 0) > 0.48:
                    flag(
                        "逐字回听低置信段落",
                        source=key,
                        time=r["start"],
                        text=r["text"],
                        uncertain=r.get("uncertain", []),
                    )
                if not any(
                    voices[cue["clip"]]["src"] == key
                    and cue["start"] < r["stop"]
                    and cue["stop"] > r["start"]
                    for cue in data["cues"]
                ):
                    flag("保留原声但缺少字幕", source=key, time=r["start"], text=r["text"])
            if not used and tags:
                flag("核对被删的专业判断", source=key, time=r["start"], text=r["text"], tags=tags)
            if used and topics(r["text"], "steps") and not data.get("actions"):
                flag("核对纯口播是否实际包含上脸手法", source=key, time=r["start"], text=r["text"])
    directions = within(p.base, "notes/direction.json")
    if directions.is_file():
        for key, rec in read(directions)["transcripts"].items():
            if key not in sources:
                valuable = [t["id"] for t in rec["moments"] if t["signals"]]
                if valuable:
                    flag("未使用声轨仍有判断候选，核对是否不同版本", source=key, moments=valuable)
    for c in voices.values():
        if not any(x["clip"] == c["id"] for x in data["cues"]):
            flag("整段原声没有字幕", clip=c["id"])
    for i, cue in enumerate(data["cues"]):
        c = voices[cue["clip"]]
        rows = drafts[c["src"]]
        a, b = cue["start"], cue["stop"]
        heard = reference(rows or [], a, b)
        issues = cue_issues(cue["text"], heard)
        if len(norm(cue["text"])) / (b - a) > 10:
            issues.append("手机阅读速度")
        if issues:
            flag(
                "、".join(issues),
                cue=i + 1,
                source=c["src"],
                time=a,
                at=p.cues[i][0],
                caption=cue["text"],
                heard=heard,
            )
    for action in data.get("actions", []):
        flag(
            "核对触肤前、离手及反馈"
            if action["stop"] - action["start"] >= 0.35
            else "保护窗口过短",
            source=action["src"],
            label=action["label"],
            span=[action["start"], action["stop"]],
        )
    for i, l in enumerate(data.get("layers", [])):
        if l["kind"] != "note":
            flag(
                "核对落点、运动和遮挡",
                layer=i + 1,
                span=l["span"],
                point=l["point"],
                tracking=l.get("tracking_status", "手动"),
            )
    for key in sorted({m["board"] for m in p.shots if "board" in m}):
        flag("核对对照角度、原图色号与实拍原句", board=key)
    if p.conversions:
        flag("对照原片验色，核对肤色、粉底边界、唇色", sources=sorted(p.conversions))
    if data.get("kind") == "tutorial" and not (p.cards and p.practice):
        flag("确认本期教程精简交付范围")
    inv = within(p.base, "notes/intake.json")
    if inv.exists():
        for item in read(inv)["files"]:
            if item["kind"] in ("image", "note") or item.get("warning"):
                flag("核对旁注、试色或缺件处置", material=item["id"])
    return dict(
        state="candidate",
        rough=bool(data.get("rough_cut")),
        items=tasks,
        review_required=True,
        unverified=["专业取舍", "原声与气口", "动作和遮挡", "色彩真实性", "配乐授权"],
    )


def acceptance(form, report):
    require(not report["rough"], "仍为自动粗剪。请对照原片完成剪辑，再另起运行。")
    decisions = form.get("decisions", {})
    require(
        isinstance(decisions, dict) and set(decisions) == {q["id"] for q in report["items"]},
        "待核对项与当前版本不一致",
    )
    comments = [v.strip() for v in decisions.values() if isinstance(v, str)]
    require(len(comments) < 3 or len(set(comments)) > 1, "请记录各处实际依据，不得批量勾选")
    for item in report["items"]:
        comment = decisions[item["id"]]
        require(
            isinstance(comment, str) and len(comment.strip()) >= 6,
            item["id"] + " 需要回听或看片依据",
        )
    require(
        isinstance(form.get("notes"), str) and len(form["notes"].strip()) >= 10,
        "请记录本次真实审片的取舍和发现",
    )
    require(form.get("role") in ("agent", "human"), "请如实记录审片者类型")
    return True
