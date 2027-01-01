"""Screen camera time, including speech gaps. No classifier can certify an empty gesture."""

import math
import subprocess as sp
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw

from .paths import dump, read, require, sha, within
from .preferences import atomic, locked

RATE = 12
WIDTH, HEIGHT = 160, 96


def peaks(stream):
    prev = None
    result = []
    n = 0
    while raw := stream.read(WIDTH * HEIGHT):
        require(len(raw) == WIDTH * HEIGHT, "Incomplete motion sample")
        frame = (
            np.frombuffer(raw, dtype=np.uint8).reshape(HEIGHT, WIDTH).astype("int16")
        )
        t = n / RATE
        n += 1
        if prev is not None:
            diff = np.abs(frame - prev)
            local = diff.reshape(12, 8, 20, 8).mean(axis=(1, 3))
            score = float(local.max())
            if score >= 6 or float(diff.mean()) >= 1.6:
                # Keep short windows even in continuous movement. Each retains its own peak frame.
                if (
                    not result
                    or t - result[-1]["stop"] > 0.26
                    or t - result[-1]["start"] > 2
                ):
                    result.append(
                        dict(start=round(max(0, t - 1 / RATE), 4), stop=0, score=0)
                    )
                item = result[-1]
                if score > item["score"]:
                    y, x = np.unravel_index(local.argmax(), local.shape)
                    item.update(
                        score=round(score, 2), peak=round(t, 4), tile=[int(x), int(y)]
                    )
                item["stop"] = round(t + 1 / RATE, 4)
        prev = frame
    return dict(schema=1, hz=RATE, samples=n, events=result)


def index(view, dest):
    # Decode exactly once for both the contact sheet and the motion scan.
    graph = f"[0:v:0]split=2[x][y];[x]fps=1/2,scale=384:-2,tile=4x5[grid];[y]fps={RATE},scale={WIDTH}:{HEIGHT}:flags=area,format=gray[trace]"
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-n",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(view),
        "-filter_complex",
        graph,
        "-map",
        "[grid]",
        "-q:v",
        "3",
        str(dest / "source-%04d.jpg"),
        "-map",
        "[trace]",
        "-c:v",
        "rawvideo",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    with sp.Popen(args, stdout=sp.PIPE) as proc:
        try:
            result = peaks(proc.stdout)
        except BaseException:
            proc.kill()
            raise
        require(proc.wait() == 0, "Motion scan failed")
    dump(dest / "motion.json", result)


def gaps(rows, length):
    """Return unsaid camera intervals. Includes take heads/tails and gaps inside one ASR row."""
    spans = []
    for row in rows:
        spans.extend(
            [(w[0], w[1]) for w in row.get("words", []) if w[1] > w[0]]
            or [(row["start"], row["stop"])]
        )
    return complement(spans, length, 0.32)


def complement(spans, length, minimum=0.001):
    pos = 0.0
    out = []
    for lo, hi in sorted(spans) + [(length, length)]:
        if lo > length:
            break
        if lo - pos >= minimum:
            out.append([round(pos, 4), round(lo, 4)])
        pos = max(pos, hi)
    return out


def overlaps(events, a, b):
    return [x for x in events if x["start"] < b and x["stop"] > a]


def windows(events, periods):
    results = []
    cursor = 0
    for a, b in periods:
        while cursor < len(events) and events[cursor]["stop"] <= a:
            cursor += 1
        j = cursor
        peaks_in = []
        while j < len(events) and events[j]["start"] < b:
            e = events[j]
            peaks_in.append(round(min(b, max(a, e["peak"])), 3))
            j += 1
        if peaks_in:
            results.append(dict(span=[a, b], at=peaks_in))
    return results


def camera(scan, rows, length):
    ranges = gaps(rows, length)
    return dict(
        samples=scan["samples"],
        hz=scan["hz"],
        gaps=ranges,
        motion_in_gaps=windows(scan["events"], ranges),
        instruction="在该机原始时间核对静音、停顿和移动，前后各多看半秒。动作确认后登记，低运动也不能据此剪掉。",
    )


def analysis(p, key):
    path = p.media[key]
    base = within(p.base, "notes/" + path.stem + "-source")
    receipt = within(base, "analysis.json")
    trace = within(base, "motion.json")
    if not (receipt.is_file() and trace.is_file()):
        return None
    r = read(receipt)
    if r["recipe"]["input"] != sha(path) or r["outputs"].get("motion.json") != sha(
        trace
    ):
        return None
    return read(trace)


def inspect_edits(p, drafts, flag):
    """Always source-derived. A skipped scan is itself a review obligation."""
    from .editorial import transcript

    folder = within(p.base, "notes/intake.json")
    used = {s["src"] for s in p.shots if "src" in s}
    cameras = set(used)
    inv = read(folder)["files"] if folder.is_file() else []
    cameras.update(
        f["id"]
        for f in inv
        if f.get("canvas")
        and "参考" not in f.get("role_hint", "")
        and not f.get("warning")
    )
    for key in sorted(cameras):
        if key not in p.media:
            flag("请核对未列入工程的机位", code="source", source=key)
            continue
        if not any(q["src"] == key for q in p.shots if "src" in q):
            flag(
                "未使用的相机，确认有无独有手法、试色或条件", source=key, code="source"
            )
            continue
        p.source(key, end=0)
        data = p._probes[key]
        track = next(t for t in data["streams"] if t["codec_type"] == "video")
        length = float(track.get("duration") or data["format"].get("duration") or 0)
        trace = analysis(p, key)
        if not trace or not trace["samples"] or length <= 0:
            flag("缺画面分析，逐段核对机位原片与删留", source=key, code="source")
        events = trace["events"] if trace else []
        # Count only visible, original-speed, non-dissolving output. Never map an external voice onto camera time.
        occupied = []
        for m in p.shots:
            if m.get("src") != key or m.get("speed", 1) != 1:
                continue
            occupied.append(
                (
                    m["start"] + m.get("dissolve", 0),
                    min(m["stop"], m["start"] + m["frames"] / p.canvas.fps),
                )
            )
        # Splits are reviewed too, even if every source frame exists somewhere on the output.
        raw_spans = [(m["start"], m["stop"]) for m in p.shots if m.get("src") == key]
        deleted = complement(occupied, length, 0.5 / p.canvas.fps)
        for i in range(len(deleted)):
            group = deleted[i : i + 1]
            flag(
                "删去、变速或叠化处逐段核对动作与反应",
                source=key,
                code="cut",
                spans=group,
                motion=windows(events, group),
            )
        seams = []
        for a, b in raw_spans:
            if b < length - 1 / p.canvas.fps and overlaps(events, b - 0.15, b + 0.15):
                seams.append(round(b, 3))
        if seams:
            flag(
                "运动中换景，查同一动作是否被切分或倒序",
                code="seam",
                source=key,
                times=seams,
            )
        rows = drafts[key] if key in drafts else transcript(p, key)
        silent = windows(events, gaps(rows or [], length))
        confirmed = [
            (m["start"], m["stop"])
            for m in p.data.get("actions", [])
            if m["src"] == key and m.get("origin") != "suggested"
        ]
        for i in range(len(silent)):
            group = silent[i : i + 1]
            flag(
                "无同期对白时画面有变化，核对触肤、等待与反馈",
                source=key,
                code="silent",
                windows=group,
                registered=[
                    list(t)
                    for t in confirmed
                    if any(t[0] < w["span"][1] and t[1] > w["span"][0] for w in group)
                ],
            )
        if p.data.get("kind") == "talk" and not p.data.get("actions") and events:
            flag(
                "纯口播有画面运动，确认没有试色、使用示范或对镜自测",
                source=key,
                code="talk",
            )
        # The absence of dialogue or detectable motion never proves that a face was idle.


def guard_path(p):
    return within(p.base, "notes/gestures.json")


def register(p, revise=None):
    marks = p.data.get("actions", [])
    require(
        marks and not any(m.get("origin") == "suggested" for m in marks),
        "逐笔核实动作起止并替换自动建议后再保护",
    )
    with locked(p.base):
        require(sha(p.file) == p.loaded_hash, "工程已变化，请重新保护")
        path = guard_path(p)
        old = read(path) if path.exists() else {"sources": {}, "actions": []}
        if revise is not None:
            from datetime import datetime, timezone

            require(
                len(revise.strip()) >= 6 and path.is_file(),
                "请说明复看依据与改动原因，首次登记无需 --revise",
            )
            backup = within(
                p.base,
                "notes/history/windows-"
                + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
                + ".json",
            )
            atomic(backup, dict(previous=old, reason=revise))
            old = {"sources": {}, "actions": [], "revision": revise}
        digests = {}
        for m in marks:
            key = m["src"]
            if key not in digests:
                digests[key] = sha(p.media[key])
            digest = digests[key]
            require(old["sources"].get(key, digest) == digest, "已保护机位发生变化")
            old["sources"][key] = digest
            clean = {k: m[k] for k in ("src", "start", "stop", "label")}
            if clean not in old["actions"]:
                old["actions"].append(clean)
        atomic(path, old)
        print("Protected", len(old["actions"]), path)


def protect(p, cuts):
    from tools.check_actions import audit

    path = guard_path(p)
    if p.replay or getattr(p, "replacing_guard", False) or not path.is_file():
        return
    guard = read(path)
    for key, digest in guard["sources"].items():
        require(
            key in p.media and sha(p.media[key]) == digest, "已保护的机位缺失或已变化"
        )
    hits = audit(dict(fps=p.canvas.fps, cuts=cuts), guard["actions"])
    for m, t in zip(guard["actions"], hits):
        require(
            any(
                z["src"] == m["src"]
                and z["start"] <= m["start"]
                and z["stop"] >= m["stop"]
                and z.get("origin") != "suggested"
                for z in p.data.get("actions", [])
            )
            and any(
                end <= p.duration - p.data.get("end_fade", 0.28) + 1e-6
                for _, end in t["full"]
            ),
            "已保护手法被漏标或中断：" + m["label"],
        )


def look(p, key, a, b, hz=12):
    """Time-labelled contact strips for the original camera, never a handoff proxy."""
    require(
        math.isfinite(a)
        and math.isfinite(b)
        and 0 <= a < b <= a + 20
        and 1 <= hz <= 30,
        "每次查看最长 20 秒，采样率 1 至 30",
    )
    view = p.source(key, end=b)
    parent = within(p.base, "notes/looks")
    parent.mkdir(exist_ok=True)
    from .art import font

    count = math.ceil((b - a) * hz)
    w, h = (
        (224, 320)
        if p._probes[key]["streams"]
        and next(t for t in p._probes[key]["streams"] if t["codec_type"] == "video")[
            "width"
        ]
        < next(t for t in p._probes[key]["streams"] if t["codec_type"] == "video")[
            "height"
        ]
        else (320, 192)
    )
    vf = f"fps={hz},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    with TemporaryDirectory(dir=parent) as tmp:
        folder = Path(tmp)
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-protocol_whitelist",
                "file,pipe",
                "-ss",
                str(a),
                "-i",
                str(view),
                "-an",
                "-t",
                str(b - a),
                "-vf",
                vf,
                "-frames:v",
                str(count),
                "-q:v",
                "3",
                str(folder / "%05d.jpg"),
            ],
            check=True,
        )
        frames = sorted(folder.glob("*.jpg"))
        require(frames, "该区间没有画面")
        for page, i in enumerate(range(0, len(frames), 20)):
            sheet = Image.new("RGB", (4 * w, 5 * (h + 28)), "#211f20")
            g = ImageDraw.Draw(sheet)
            for j, file in enumerate(frames[i : i + 20]):
                x = (j % 4) * w
                y = j // 4 * (h + 28)
                with Image.open(file) as frame:
                    sheet.paste(frame, (x, y))
                g.text(
                    (x + 6, y + h + 1),
                    f"{a + (i + j) / hz:07.3f} s",
                    font=font("sans", 17, 500),
                    fill="#f8e9ce",
                )
            out = parent / f"{key}-{a:.4f}-{b:.4f}-{hz}-{page + 1:03d}.jpg"
            sheet.save(out, quality=94)
            print("Sample grid", out)
