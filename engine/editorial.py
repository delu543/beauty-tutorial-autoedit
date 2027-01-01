"""Source-linked, fail-closed editorial handoff. A media check is never a sign-off."""

import re
from difflib import SequenceMatcher

from . import meaning, motion
from .director import WORDS, topics
from .paths import read, require, sha, within


def norm(x):
    return re.sub(r"[\W_]+", "", x.casefold())


def cue_issues(text, reference):
    a, b = norm(meaning.canonical(text)), norm(meaning.canonical(reference))
    codes = []
    if not b or (
        a not in b and SequenceMatcher(None, a, b, autojunk=False).ratio() < 0.52
    ):
        codes.append("对白不匹配")
    codes.extend(meaning.differences(text, reference))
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
    if record["recipe"]["input"] != sha(src) or record["outputs"].get(
        "draft.json"
    ) != sha(draft):
        return None
    return read(draft)


def reference(rows, a, b):
    text = []
    for r in rows:
        if r["stop"] <= a or r["start"] >= b:
            continue
        if r.get("words"):
            text.extend(
                x[2] for x in r["words"] if a - 0.025 <= (x[0] + x[1]) / 2 < b + 0.025
            )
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
    actions = data.get("actions", [])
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
                    flag(
                        "保留原声但缺少字幕",
                        source=key,
                        time=r["start"],
                        text=r["text"],
                    )
            held = [
                c
                for c in voices.values()
                if c["src"] == key and c["start"] < r["stop"] and c["stop"] > r["start"]
            ]
            if used:
                # Compare the union of ALL takes, so an intentional reorder isn't reported as deletion.
                wordlist = r.get("words", [])
                removed = [
                    w[2]
                    for w in wordlist
                    if not any(
                        c["start"] - 0.025 <= (w[0] + w[1]) / 2 < c["stop"] + 0.025
                        for c in held
                    )
                ]
                omitted = motion.complement(
                    [
                        (max(0, c["start"] - r["start"]), c["stop"] - r["start"])
                        for c in held
                    ],
                    r["stop"] - r["start"],
                    0.055,
                )
                if (removed or omitted and not wordlist) and (
                    tags
                    or meaning.salient(r["text"])
                    or meaning.GESTURE.search(r["text"])
                ):
                    flag(
                        "只保留部分原句，核对前提、语气、纠正和停止条件",
                        code="partial",
                        source=key,
                        time=r["start"],
                        text=r["text"],
                        removed="".join(removed) or "无词时间，回听整句",
                    )
                uncovered = [
                    w[2]
                    for w in wordlist
                    if any(c["start"] <= (w[0] + w[1]) / 2 < c["stop"] for c in held)
                    and not any(
                        voices[u["clip"]]["src"] == key
                        and u["start"] - 0.025 <= (w[0] + w[1]) / 2 < u["stop"] + 0.025
                        for u in data["cues"]
                    )
                ]
                if uncovered and norm("".join(uncovered)):
                    flag(
                        "保留的原声中有词未被字幕覆盖",
                        source=key,
                        time=r["start"],
                        words="".join(uncovered),
                    )
            if not used and (tags or meaning.salient(r["text"])):
                flag(
                    "核对被删的专业判断",
                    source=key,
                    time=r["start"],
                    text=r["text"],
                    tags=tags,
                )
            if used and (
                topics(r["text"], "steps") or meaning.GESTURE.search(r["text"])
            ):
                if not any(
                    m["src"] == key
                    and m.get("origin") != "suggested"
                    and any(
                        max(r["start"], c["start"], m["start"])
                        < min(r["stop"], c["stop"], m["stop"])
                        for c in held
                    )
                    for m in actions
                ):
                    flag(
                        "逐句核对实际手法、异步画面或仅为讲解",
                        code="gesture",
                        spoken=[
                            [
                                round(
                                    c["at"] + max(r["start"], c["start"]) - c["start"],
                                    6,
                                ),
                                round(
                                    c["at"] + min(r["stop"], c["stop"]) - c["start"], 6
                                ),
                            ]
                            for c in held
                        ],
                        source=key,
                        time=r["start"],
                        text=r["text"],
                    )
            if used and re.search("说反|说错|不对我|改口|讲反", r["text"]):
                flag(
                    "只听声音能否学对，避免撤回的口误变成指令",
                    code="correction",
                    source=key,
                    time=r["start"],
                    text=r["text"],
                )
    directions = within(p.base, "notes/direction.json")
    if directions.is_file():
        for key, rec in read(directions)["transcripts"].items():
            if key not in sources:
                valuable = [t["id"] for t in rec["moments"] if t["signals"]]
                if valuable:
                    flag(
                        "未使用声轨仍有判断候选，核对是否不同版本",
                        source=key,
                        moments=valuable,
                    )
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
    blockers = []
    if any(
        m.get("origin") == "suggested" or m.get("label") == "待逐笔定位"
        for m in actions
    ):
        blockers.append("请逐笔替换初排动作，不可把自动推测当确认")
    if hasattr(p, "media"):
        motion.inspect_edits(p, drafts, flag)
        if actions:
            guard = motion.guard_path(p)
            registered = read(guard)["actions"] if guard.exists() else []
            if any(
                not any(
                    all(m[k] == z[k] for k in ("src", "start", "stop", "label"))
                    for z in registered
                )
                for m in actions
            ):
                blockers.append("尚有核心手法未登记，回看后用 protect 再生成候选")
    screen(p, flag)
    return dict(
        schema=2,
        action_output=[
            dict(src=it["src"], source=it["source"], output=span)
            for it in getattr(p, "action_report", [])
            for span in it["full"]
            if span[1] <= p.duration - data.get("end_fade", 0.28) + 1e-6
        ],
        blockers=blockers,
        duration=getattr(p, "duration", 0),
        state="candidate",
        rough=bool(data.get("rough_cut")),
        items=tasks,
        review_required=True,
        unverified=["专业取舍", "原声与气口", "动作和遮挡", "色彩真实性", "配乐授权"],
    )


def screen(p, flag):
    """These are viewing questions, never an instruction to shorten or invent material."""
    data = p.data
    for i, card in enumerate(data.get("cards", [])):
        t = card["at"]
        nearby = [c[2] for c in p.cues if c[0] - 1 <= t < c[1] + 1]
        text = " ".join(" ".join(row) for row in card["rows"])
        flag(
            "跟练卡对照原话、手写依据与停止条件",
            code="card",
            card=i + 1,
            at=t,
            card_text=text,
            nearby=nearby,
        )
    for n, m in enumerate(p.shots):
        if "board" in m:
            if n == 0 or "board" in p.shots[n - 1] or not m.get("dissolve"):
                flag(
                    "首屏或连续独立图版，核对能否回实拍及明度衔接",
                    code="screen",
                    at=m.get("at", 0),
                )
    overlays = data.get("layers", [])
    for i, lay in enumerate(overlays):
        if lay["kind"] != "note":
            continue
        a, b = lay["span"]
        text = lay["text"]
        nearby = [x[2] for x in p.cues if x[0] < b and x[1] > a]
        multiple = any(
            lay is not l and l["span"][0] < b and l["span"][1] > a for l in overlays
        )
        reason = "核对注脚原始出处"
        if norm(text) in norm("".join(nearby)):
            reason += "，疑似复读字幕"
        if multiple or len(norm(text)) > 8 * (b - a):
            reason += "，手机注意力可能分散"
        flag(reason, code="note", at=a, layer=i + 1, caption=text, nearby=nearby)
    cues = p.cues
    if cues and getattr(p, "duration", 0) > cues[-1][1] + 3:
        flag(
            "末句后仍有较长画面，确认自然收束与音乐包络", code="ending", at=cues[-1][1]
        )
    for i, (a, b, c) in enumerate(cues):
        if b - a < 0.65 and len(norm(c)) >= 3:
            flag("短闪字幕，手机核对意群与可读时间", cue=i + 1, at=a, caption=c)


FIELDS = (
    "normal_speed_listening",
    "compare_raw_skin",
    "gestures_and_occlusion",
    "terms_and_conditions",
    "phone_and_cards",
    "music_and_rights",
)
LENSES = ("teaching", "personality", "phone", "sound", "reference")
RESOLUTIONS = {
    "cut": ("idle", "duplicate", "non_demo", "covered"),
    "silent": ("protected", "idle", "duplicate", "non_demo", "covered"),
    "gesture": ("protected", "non_demo", "covered"),
    "partial": ("condition_kept", "repetition", "withdrawn", "asr_error"),
    "source": ("alternate", "inspected", "duplicate"),
    "talk": ("non_demo",),
}
UNFINISHED = re.compile(
    r"返工|需重剪|需修改|未通过|没通过|有待确认|未核准|无法核对|仍存在|未消除|未确定|不宜交付|不能确认|无法确认|未审|未听|未看|未解决|未修复|未核实|未检查|没听|没看|尚未|没有解决|没解决|不通过|不合格|不确定|无法判[断定]|待[审查核定改]|未完成|(?:不能|不可|禁止|暂停|拒绝|不予|暂缓)交付|\b(?:reject|pending|todo|uncertain|fail|unresolved)\b",
    re.I,
)


def template(pending, candidate):
    decisions = {}
    for item in pending["items"]:
        row = dict(status="pending", evidence="")
        if item.get("code") in RESOLUTIONS:
            row["finding"] = ""
        decisions[item["id"]] = row
    return dict(
        schema=2,
        candidate=candidate,
        reviewer="",
        role="",
        decisions=decisions,
        director={
            k: dict(at=None, evidence="", **({"case": ""} if k == "reference" else {}))
            for k in LENSES
        },
        notes="",
        **{k: False for k in FIELDS},
    )


def proof(text, minimum, context):
    require(
        isinstance(text, str)
        and len(norm(text)) >= minimum
        and not UNFINISHED.search(text),
        context + " 仍待核实或缺具体依据，请修改后重审",
    )


def matching_action(item, actions, at):
    """Link a review point to the actual marked source, or to its simultaneous voiceover."""
    for action in actions:
        start, end = action["output"]
        if not start <= at < end:
            continue
        if item["code"] == "silent":
            if action["src"] != item["source"]:
                continue
            t = round(action["source"][0] + at - start, 6)
            if any(w["span"][0] <= t < w["span"][1] for w in item["windows"]):
                return True
        if item["code"] == "gesture" and any(a <= at < b for a, b in item["spoken"]):
            return True
    return False


def acceptance(form, report):
    require(not report["rough"], "仍为自动粗剪。请对照原片完成剪辑，再另起运行。")
    require(not report.get("blockers"), "；".join(report.get("blockers", [])))
    require(
        form.get("schema") == report.get("schema") == 2, "需使用本候选的结构化审片表"
    )
    require(
        form.get("role") in ("agent", "human")
        and isinstance(form.get("reviewer"), str)
        and form["reviewer"].strip(),
        "请如实记录审片者类型与署名",
    )
    require(all(form.get(k) is True for k in FIELDS), "尚未完成六项审片")
    decisions = form.get("decisions")
    require(
        isinstance(decisions, dict)
        and set(decisions) == {q["id"] for q in report["items"]},
        "待核对项与当前版本不一致",
    )
    seen = set()
    for item in report["items"]:
        key = item["id"]
        answer = decisions[key]
        require(
            isinstance(answer, dict) and answer.get("status") == "pass",
            key + " 未明确通过，请回到原片核对",
        )
        proof(answer.get("evidence"), 8, key)
        caption = norm(re.sub(r"[Qq]?\d+", "", answer["evidence"]))
        require(caption not in seen, key + " 需要独立看片依据，不能只换编号")
        seen.add(caption)
        options = RESOLUTIONS.get(item.get("code"))
        if options:
            require(
                answer.get("finding") in options,
                key + " 需要明确处理结果 " + " / ".join(options),
            )
            if answer["finding"] in ("protected", "covered", "duplicate"):
                at = answer.get("at")
                require(
                    type(at) in (float, int) and 0 <= at < report["duration"],
                    key + " 缺少替代或保留处的成片秒数",
                )
                if answer["finding"] == "protected":
                    require(
                        matching_action(item, report.get("action_output", []), at),
                        key
                        + " 需在本段登记的完整手法中定位，异步示范用 covered 并说明对应关系",
                    )
    from .atlas import cases

    lenses = form.get("director", {})
    require(isinstance(lenses, dict) and set(lenses) == set(LENSES), "缺少导演观察")
    for field in LENSES:
        row = lenses[field]
        require(
            isinstance(row, dict)
            and type(row.get("at")) in (float, int)
            and 0 <= row["at"] < report["duration"],
            field + " 请输入成片上的观察时间",
        )
        proof(row.get("evidence"), 10, field)
        if field == "reference":
            require(row.get("case") in cases(), "需提供实际对看的参照编号")
        text = norm(row["evidence"])
        require(text not in seen, "需分别记录各项观察")
        seen.add(text)
    proof(form.get("notes"), 10, "全片结论")
    return True
