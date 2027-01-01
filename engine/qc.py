"""Check encoded deliveries, generate contact sheets and seal each candidate."""

import itertools
import subprocess as sp

import numpy as np
from PIL import Image, ImageDraw

from .art import font
from .audio import measure
from .paths import RATE, cmd, dump, probe, read, require, sha, stamp
from .picture import preflight
from .practice import packages, test_page
from .project import captions


def specs(file, p, long_edge):
    width, height = p.canvas.at(long_edge)
    FPS = p.canvas.fps
    data = probe(file)
    video, audio = [
        next(t for t in data["streams"] if t["codec_type"] == kind) for kind in ("video", "audio")
    ]
    for k, v in dict(
        width=width,
        height=height,
        codec_name="h264",
        avg_frame_rate=f"{FPS}/1",
        color_transfer="bt709",
        color_primaries="bt709",
        color_space="bt709",
        color_range="tv",
        pix_fmt="yuv420p",
        nb_frames=str(p.frames),
    ).items():
        require(video[k] == v, f"Bad {file.name} {k}: {video[k]}")
    require(
        audio["codec_name"] == "aac"
        and int(audio["sample_rate"]) == RATE
        and audio["channels"] == 2,
        "Bad audio format",
    )
    for t in (video, audio):
        require(
            abs(float(t["start_time"])) < 0.002
            and abs(float(t["duration"]) - p.duration) < 1 / FPS,
            "A/V drift",
        )
    result = measure(file)
    require(
        abs(result["lufs"] + 14.5) <= 0.5 and result["true_peak"] <= -1,
        "Encoded audio out of range: " + str(result),
    )
    digest = cmd(
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-i",
        file,
        "-map",
        "0:a:0",
        "-c:a",
        "copy",
        "-f",
        "hash",
        "-hash",
        "sha256",
        "-",
        capture=True,
        text=True,
    ).strip()
    return dict(
        file=file.name,
        width=width,
        height=height,
        fps=FPS,
        frames=p.frames,
        duration=p.duration,
        audio=digest,
        **result,
    )


def screen(file, p, folder, contact):
    FPS = p.canvas.fps
    w, h = p.canvas.at(384)
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-nostdin",
        "-threads",
        "4",
        "-i",
        str(file),
        "-an",
        "-sn",
        "-filter_threads",
        "2",
        "-vf",
        f"scale={w}:{h}:flags=fast_bilinear",
        "-pix_fmt",
        "rgb24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
    ]
    every = max(1, round(p.style["delivery"]["sheet_interval"] * FPS))
    prev = None
    index = 0
    shots = {round(m["at"] * FPS) for m in p.shots}
    still = {
        i
        for m in p.shots
        if "board" in m
        for i in range(round(m["at"] * FPS), round(m["end"] * FPS))
    }
    dark = []
    changes = []
    taken = 0
    with sp.Popen(args, stdout=sp.PIPE, bufsize=1024 * 1024) as proc:
        try:
            while True:
                raw = proc.stdout.read(w * h * 3)
                if not raw:
                    break
                require(len(raw) == w * h * 3, "Truncated frame")
                rgb = np.frombuffer(raw, "uint8").reshape(h, w, 3)
                light = rgb[10:-10:2, ::2].mean(axis=2)
                if light.mean() < 12:
                    dark.append(index)
                delta = float(np.abs(light - prev).mean()) if prev is not None else 0.0
                changes.append(delta)
                prev = light
                if contact and (index % every == 0 or index == p.frames - 1 or index in shots):
                    pos = taken % 32
                    if pos == 0:
                        sheet = Image.new("RGB", ((w + 2) * 4, (h + 2) * 8), "#221c1b")
                    tile = Image.fromarray(rgb)
                    draw = ImageDraw.Draw(tile)
                    draw.rectangle((0, 0, 84, 20), fill="#241f1f")
                    draw.text(
                        (1, 0),
                        stamp(index / FPS) + f".{index % FPS:02d}",
                        fill="white",
                        font=font("grotesk", 15, 540),
                    )
                    sheet.paste(tile, ((pos % 4) * (w + 2), (pos // 4) * (h + 2)))
                    if pos == 31 or index == p.frames - 1:
                        sheet.save(folder / f"sheet-{taken // 32 + 1:03d}.jpg", quality=94)
                    taken += 1
                index += 1
            require(proc.wait() == 0 and index == p.frames, "Incomplete video decode")
        finally:
            if proc.poll() is None:
                proc.terminate()
    stops = []
    for val, g in itertools.groupby(
        range(1, index), lambda i: i not in still and i not in shots and changes[i] < 0.35
    ):
        group = list(g)
        if val and len(group) >= 7:
            stops.append([group[0] / FPS, len(group)])
    large = sorted(
        [
            (round(t, 3), i / FPS)
            for i, t in enumerate(changes)
            if i not in shots and i not in still
        ],
        reverse=True,
    )[:10]
    report = dict(
        frames=index, samples=taken, black_frames=dark, review_stills=stops, review_changes=large
    )
    dump(folder / (file.stem + "-decode.json"), report)
    require(
        not any(i < p.frames - round(0.12 * FPS) for i in dark),
        "Unexpected black frame outside final fade",
    )
    return report


def verify(p, run, rechecking=False):
    q = run / "qc"
    out = run / "delivery"
    provenance = read(q / "provenance.json")
    require(
        provenance == p.provenance(run),
        "Engine, snapshot or source changed. Use the original release and inputs.",
    )
    require(
        read(run / "work/episode.json") == p.raw
        and read(run / "work/effective.json") == p.data
        and read(run / "work/style.json") == p.style,
        "Project diverged from the candidate snapshot",
    )
    require(
        (out / "film.srt").read_text(encoding="utf8") == captions(p.cues), "Wrong subtitle file"
    )
    require(read(q / "color.json") == p.conversions, "Color recipe changed")
    require(read(q / "actions.json") == p.action_report, "Action results changed")
    checks = read(q / "edges.json")
    require(
        len(checks) == 2 * len(p.data["voice"])
        and all(not x["alert"] and x["dbfs"] <= p.style["audio"]["edge_limit"] for x in checks)
        and read(q / "cut-alerts.json") == [],
        "Missing, stale or nonempty cut report",
    )
    qc_out = rechecking / "qc" if rechecking else q
    results = []
    for key, width in [("4k", 3840), ("1080p", 1920)]:
        file = out / f"film-{key}.mp4"
        result = specs(file, p, width)
        screen(file, p, qc_out, width == 3840)
        print(
            "PASS",
            key,
            result["frames"],
            "frames",
            result["lufs"],
            "LUFS",
            result["true_peak"],
            "dBTP",
            flush=True,
        )
        results.append(result)
    require(results[0]["audio"] == results[1]["audio"], "Delivery soundtrack mismatch")
    for size in ("landscape", "mobile") if p.cards else []:
        require(
            len(list((out / size).glob("*.jpg"))) == len(p.data["cards"]), "Card count mismatch"
        )
        for i in range(len(p.data["cards"])):
            with Image.open(out / size / f"{i + 1:02d}.jpg") as card:
                card.load()
                require(list(card.size) == p.style["delivery"][size], "Card resolution mismatch")
    if p.practice:
        test_page(p, run, qc_out)
    else:
        require(
            not (out / "index.html").exists() and not (out / "practice.zip").exists(),
            "Unexpected practice files",
        )
    if not p.cards:
        require(
            not any(
                (out / n).exists() for n in ("landscape", "mobile", "mobile.zip", "landscape.zip")
            ),
            "Unexpected cards",
        )
    dump(qc_out / "streams.json", results)
    return results


def inventory(out):
    return {
        str(f.relative_to(out)): sha(f)
        for f in sorted(out.rglob("*"))
        if f.is_file() and f.name != ".DS_Store"
    }


def evidence(run):
    q = run / "qc"
    return {
        name: sha(q / name)
        for name in [
            "checksums.json",
            "provenance.json",
            "actions.json",
            "timeline.json",
            "edges.json",
            "cut-alerts.json",
            "layers.json",
            "alignment.json",
            "mix.json",
            "codecs.json",
            "color.json",
            "editorial.json",
        ]
    }


def seal(p, run):
    packages(p, run)
    manifest = inventory(run / "delivery")
    dump(run / "qc/checksums.json", manifest)
    from .editorial import report

    pending = report(p)
    for item in read(run / "qc/layers.json"):
        if item.get("hidden"):
            n = len(pending["items"]) + 1
            first = item["path"].index(None)
            pending["items"].append(
                dict(
                    id=f"Q{n:04d}",
                    issue="局部跟踪失去纹理，已隐藏标注，请重选或改手动",
                    hidden=item["hidden"],
                    time=round(item["from"] + first / p.canvas.fps, 3),
                )
            )
    dump(run / "qc/editorial.json", pending)
    dump(run / "qc/evidence.json", evidence(run))
    dump(
        run / "qc/review-template.json",
        {
            "candidate": sha(run / "qc/evidence.json"),
            "reviewer": "",
            "role": "",
            "decisions": {i["id"]: "" for i in pending["items"]},
            "normal_speed_listening": False,
            "compare_raw_skin": False,
            "gestures_and_occlusion": False,
            "terms_and_conditions": False,
            "phone_and_cards": False,
            "music_and_rights": False,
            "notes": "",
        },
    )
    print("PASS archives, hashes | candidate only, review pending:", run / "delivery", flush=True)


def recheck(p, run, handoff=False):
    require(
        inventory(run / "delivery") == read(run / "qc/checksums.json"),
        "Delivery changed, review invalid",
    )
    packages(p, run, True)
    q = run / "qc"
    require(evidence(run) == read(q / "evidence.json"), "Edited QC evidence")
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=run / "work") as scratch:
        check = Path(scratch)
        (check / "qc").mkdir()
        preflight(p, check)
        for name in ("layers.json", "alignment.json"):
            require(read(q / name) == read(check / "qc" / name), "Preflight drift: " + name)
        verify(p, run, check)
    review = run / "qc/review.json"
    if review.exists():
        form = read(review)
        require(
            form["candidate"] == sha(run / "qc/evidence.json")
            and form["reviewer"].strip()
            and all(
                form.get(k) is True
                for k in (
                    "normal_speed_listening",
                    "compare_raw_skin",
                    "gestures_and_occlusion",
                    "terms_and_conditions",
                    "phone_and_cards",
                    "music_and_rights",
                )
            ),
            "Missing or stale review fields",
        )
        from .editorial import acceptance

        acceptance(form, read(q / "editorial.json"))
        print("Review recorded:", form["role"], form["reviewer"])
        if handoff:
            print("PASS reviewed delivery", run / "delivery")
    else:
        require(not handoff, "尚未完成逐项审片。先核对 qc/editorial.json 与 review-template.json")
        print("Automatic checks passed. Human review still pending.")
