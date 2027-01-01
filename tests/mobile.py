"""Opt-in end-to-end matrix. Local procedural frames only, no test media in Git."""

import json
import os
import shutil
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import numpy as np

from engine import color
from engine.paths import ROOT, cmd, dump, probe, read, require, sha
from tests.synthetic import generate


def run_cmd(*args):
    return cmd(ROOT / "scripts/beauty", *args, capture=True, text=True).strip()


def cli(*args):
    out = run_cmd(*args)
    for line in out.splitlines():
        if line.startswith("PASS"):
            print(line, flush=True)
    return out


def hdr(src, transfer):
    # 10-bit gray wedge and a warm patch. Preserve VFR timestamps to catch drift.
    cmd(
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-f",
        "lavfi",
        "-i",
        "nullsrc=s=360x640:r=30:d=5,format=yuv420p10le,geq=lum='if(between(Y,200,350)*between(X,80,240),560,144+X*700/W)':cb='if(between(Y,100,175)*between(X,40,120),460,512)':cr='if(between(Y,100,175)*between(X,40,120),570,512)'",
        "-vf",
        f"select='not(eq(mod(n,5),1))',setparams=range=limited:color_primaries=bt2020:color_trc={transfer}:colorspace=bt2020nc",
        "-fps_mode",
        "vfr",
        "-threads",
        "2",
        "-color_trc",
        transfer,
        "-color_primaries",
        "bt2020",
        "-colorspace",
        "bt2020nc",
        "-color_range",
        "tv",
        "-c:v",
        "ffv1",
        src,
    )


def rgb(file, at, w=180, h=320):
    payload = cmd(
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-ss",
        at,
        "-i",
        file,
        "-an",
        "-frames:v",
        "1",
        "-vf",
        f"scale={w}:{h}",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
        capture=True,
    )
    return np.frombuffer(payload, np.uint8).reshape(h, w, 3).astype(float)


def check_color(project, src, kind):
    v = probe(src)["streams"][0]
    require(color.classify(v) == kind, "Fixture is missing the expected HDR metadata")
    original = sha(src)
    path, info = color.prepare(project, src, v)
    require(info["kind"] == kind and info["source"] == original, "Transfer detection")
    stat = path.stat().st_mtime_ns
    retry, _ = color.prepare(project, src, v)
    require(retry.stat().st_mtime_ns == stat and sha(src) == original, "HDR cache or input changed")
    record = probe(path)["streams"][0]
    require(
        record["pix_fmt"] == "yuv420p" and abs(float(record["duration"]) - 5) < 0.04, "VFR duration"
    )
    chart = rgb(path, 0.5)
    neutral = chart[45, 15:170:30].mean(axis=1)
    warm = chart[128:142, 68:111].mean(axis=(0, 1))
    require(
        min(np.diff(neutral)) > 0 and np.ptp(neutral) > 75 and warm[0] > warm[1] > warm[2],
        "HDR calibration levels or hue order incorrect",
    )
    result = dict(
        kind=kind,
        gray=neutral.round(1).tolist(),
        warm=warm.round(1).tolist(),
        frames=int(record["nb_frames"]),
    )
    print("PASS", result, flush=True)
    return result


def render(project, stem):
    cli("render", project, stem)
    cli("verify", project, stem)
    run = project / "runs" / stem
    require(read(run / "qc/cut-alerts.json") == [], "Audible edit")
    return run


def sample(project, a, b):
    start = perf_counter()
    result = json.loads(run_cmd("preview-clip", project, a, b).splitlines()[-1])
    result["wall"] = round(perf_counter() - start, 3)
    print(
        "PASS preview",
        result["frames"],
        "frames",
        result["wall"],
        "s. Mix cached:",
        result["audio_reused"],
        flush=True,
    )
    return result


def fast(root):
    project = root / "speed preview"
    cli("init", project, "--example")
    doc = read(project / "project.json")
    generate(project)
    doc.update(
        shots=[dict(src="main", start=0, stop=4, push=0.02) for _ in range(4)],
        voice=[dict(src="mic", start=0, stop=8, id=f"v{i}", at=i * 8) for i in range(2)],
        music=[],
        delivery=dict(cards=False, practice=False),
        cues=[dict(clip=f"v{i}", text="保留原声和手法", start=0.4, stop=7.6) for i in range(2)],
    )
    doc["layers"][1]["to"] = [0.67, 0.6]
    dump(project / "project.json", doc)
    first = sample(project, 2, 14)
    cli("tune", project, "--set", '{"subtitle_scale":0.93,"mist_opacity":0.23}')
    second = sample(project, "0:02", "0:14")
    require(
        not first["audio_reused"]
        and second["audio_reused"]
        and first["source_mix"] == second["source_mix"]
        and second["frames"] == 300
        and sha(first["file"]) != sha(second["file"]),
        "Cached preview",
    )
    require(not list((project / "runs").iterdir()), "Preview polluted master deliveries")
    return [first, second]


def run(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    # Keep generated approvals and test preferences out of the real library.
    os.environ["BEAUTY_CREATOR_HOME"] = str(root / ".creator")
    d = root / "phone"
    cli("init", d, "--example")
    generate(d)
    checks = []
    for transfer, kind in [(color.HLG, "hlg"), (color.PQ, "pq")]:
        src = d / "inputs" / (kind + ".mkv")
        hdr(src, transfer)
        checks.append(check_color(d, src, kind))
    # An optional fixture generated by Apple's native HEVC encoder, kept outside Git.
    src = d / "inputs" / "hlg.mkv"
    if os.getenv("BEAUTY_TEST_DV"):
        src = d / "inputs" / "apple.mov"
        shutil.copyfile(os.environ["BEAUTY_TEST_DV"], src)
        checks.append(check_color(d, src, "dv8.4-hlg"))
    config = read(d / "project.json")
    config.update(fps=30, aspect="9:16")
    config["media"]["phone"] = src.name
    for shot in config["shots"]:
        if "src" in shot:
            shot["src"] = "phone"
    config["actions"][0]["src"] = "phone"
    config["layers"][1]["to"] = [0.67, 0.60]
    config["layers"][-1]["point"] = [0.44, 0.41]
    config["layers"][-1]["end_point"] = [0.415, 0.41]
    config["cues"][0]["text"] = "先找到落笔位置，再看晕染的方向"
    dump(d / "project.json", config)
    cli("inspect", d, src.name)
    cli("tune", d, "--target", "layers:1", "--set", '{"mist_opacity":0.21}')
    base = render(d, "portrait")
    require(read(base / "qc/browser.json")["meta"][1:3] == [1080, 1920], "Portrait viewer")
    mini = sample(d, "00:01.5", "00:05.5")
    require(mini["audio_reused"] and mini["frames"] == 120, "Bad preview")
    deltas = []
    for t in (0.4, 1.3, 1.9, 3.03, 3.6):
        a = rgb(mini["file"], t)
        b = rgb(base / "delivery/film-1080p.mp4", t + 1.5)
        deltas.append(round(float(np.abs(a - b).mean()), 3))
    require(max(deltas) < 7, "Preview drift")
    print("PASS preview versus final mean RGB errors", deltas, flush=True)
    # Exercise actual installation copy and inject only test tones.
    cli(
        "preferences", "--scope", "talk", "--set", '{"hero":false,"bed_mood":"安静"}', "--confirmed"
    )
    folder = Path(run_cmd("music", "folder"))
    shutil.copyfile(d / "inputs/tone.wav", folder / "fixture.wav")
    cli(
        "music",
        "register",
        "fixture",
        "fixture.wav",
        "--license",
        "synthetic test tone",
        "--platform",
        "test",
        "--mood",
        "安静",
        "--confirmed",
    )
    stages = []
    for tag, aspect, fps, extra in [
        ("talk", "16:9", 30, "none"),
        ("course", "9:16", 25, "guide"),
        ("cards", "16:9", 25, "cards"),
    ]:
        p = root / tag
        cli("init", p)
        doc = read(p / "project.json")
        for file in ("scene.mp4", "voice.wav"):
            shutil.copyfile(d / "inputs" / file, p / "inputs" / file)
        doc.update(
            title="轻薄底妆",
            author="示范课",
            kind="talk" if tag == "talk" else "course",
            fps=fps,
            aspect=aspect,
            demonstration=tag != "talk",
            hero=dict(kicker="观察", duration=0.8),
            media={"cam": "scene.mp4", "mic": "voice.wav"},
            shots=[
                dict(src="cam", start=0, stop=2.4, role="transition", speed=1.5),
                dict(src="cam", start=2.4, stop=4),
            ],
            voice=[dict(src="mic", start=0, stop=3.2, at=0, id="v")],
            cues=[dict(clip="v", start=0.1, stop=3.1, text="看清楚再落笔")],
            actions=[] if tag == "talk" else [dict(src="cam", start=2.6, stop=3.6, label="原速")],
            layers=[dict(kind="ring", point=[0.55, 0.52], span=[2.6, 3.4])],
        )
        doc.pop("cards")
        doc.pop("chapters")
        if extra == "guide":
            doc["chapters"] = [
                dict(start=0, end=4, label="上妆", guide=["边界", "从中心开始", "少量多次"])
            ]
        if extra == "cards":
            doc["cards"] = [dict(at=2.8, title="边界", rows=[["条件", "从中心开始"]])]
        dump(p / "project.json", doc)
        if tag == "talk":
            cli("music", "use", p, "--platform", "test")
        result = render(p, "demo")
        out = result / "delivery"
        files = sorted(f.name for f in out.iterdir())
        require(
            ("index.html" in files) == (extra == "guide")
            and ("mobile.zip" in files) == (extra == "cards"),
            "Delivery mismatch",
        )
        if tag == "talk":
            require(
                files == ["film-1080p.mp4", "film-4k.mp4", "film.srt"]
                and "hero" not in read(result / "work/effective.json")
                and read(result / "work/effective.json")["music"],
                "Talk configuration",
            )
        if extra == "guide":
            with ZipFile(out / "practice.zip") as z:
                require(len(z.namelist()) == 2, "Guide-only archive")
        report = read(result / "qc/timeline.json")
        require(
            report["frames"] == round(3.2 * fps) and report["shots"][1]["at"] == 1.6,
            "Duration mapping",
        )
        stages.append(dict(kind=tag, aspect=aspect, fps=fps, files=files))
        print("PASS", tag, aspect, fps, files, flush=True)
    timings = fast(root)
    dump(
        root / "mobile.json",
        dict(matrix=stages, hdr=checks, sample=mini, deltas=deltas, timing=timings),
    )
    print("PASS mobile matrix")
