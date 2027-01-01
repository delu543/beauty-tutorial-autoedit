"""Rehearse via public commands from an arbitrary working directory."""

import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from engine.paths import ROOT, cmd, dump, read, require, sha
from tests.synthetic import generate


def run(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)

    def invoke(*args):
        cmd(ROOT / "scripts/beauty", *args, cwd=root)

    project = root / "新片 with spaces"
    synthetic = root / "selected"
    media = synthetic / "inputs"
    media.mkdir(parents=True)
    generate(synthetic)
    before = {p.name: sha(p) for p in media.iterdir()}
    cmd(
        sys.executable,
        "-I",
        "-B",
        ROOT / "scripts/client.py",
        "start",
        "--offline",
        "--project",
        project,
        "--",
        media,
        media / "voice.wav",
        cwd=root,
    )
    inventory = read(project / "notes/intake.json")
    require(
        len(inventory["files"]) == 4 and len(inventory["duplicates"]) == 1, "Attachment routing"
    )
    mapping = {Path(f["original"]).name: f["file"] for f in inventory["files"]}
    # The synthetic episode here substitutes for the agent's editorial decisions.
    config = read(ROOT / "assets/episode.example.json")
    config["profile"] = read(project / "project.json")["profile"]
    config["media"] = {key: mapping[name] for key, name in config["media"].items()}
    dump(project / "project.json", config)
    cmd(sys.executable, "-I", "-B", ROOT / "scripts/client.py", "resume", project, cwd=root)
    invoke("inspect", project, mapping["scene.mp4"])
    invoke("transcribe", project, mapping["voice.wav"])
    draft = project / "notes" / (Path(mapping["voice.wav"]).stem + "-speech") / "draft.json"
    require(isinstance(read(draft), list), "ASR invocation failed")
    print("PASS attachment intake, deduplication, project lock and resume", flush=True)
    invoke("brief", root / "brief")
    invoke("prepare", project, "preview")
    preview = project / "runs/preview"
    require(
        (preview / "work/mix.wav").is_file() and read(preview / "qc/cut-alerts.json") == [],
        "Missing preview",
    )
    invoke("render", project, "s01")
    candidate = project / "runs/s01"
    q = candidate / "qc"
    editorial = read(q / "editorial.json")
    reasons = [x["issue"] for x in editorial["items"]]
    require(any("对白不匹配" in item for item in reasons), "Test tones were accepted as speech")
    require(any("遮挡" in item for item in reasons), "No annotation check")
    require(any("离手" in item for item in reasons), "No gesture check")
    require(not (q / "review.json").exists() and editorial["review_required"], "Fabricated review")
    require(read(q / "cut-alerts.json") == [] and len(read(q / "edges.json")) == 4, "Bad cuts")
    require(len(read(q / "browser.json")["tested"]) == 6, "Missing browser exercise")
    require(len(read(q / "layers.json")) == 12, "Expected 12 layers")
    require(read(q / "film-4k-decode.json")["frames"] == 200, "Expected 200 frames")
    # Verify actual bright target centroids on both registered panels, independently of the matrix.
    im = np.asarray(Image.open(q / "plate-00-0.jpg").convert("L"))
    err = []
    for fraction in (0.06, 0.44, 0.56, 0.94):
        u = round(1280 * fraction)
        v = round(720 * 0.46)
        y, x = np.where(im[v - 45 : v + 45, u - 45 : u + 45] > 195)
        require(len(x) > 500, "Registration fiducial missing")
        err.append(round(float(np.hypot(np.mean(x) - 45, np.mean(y) - 45)), 3))
    require(max(err) < 3, "Bad rendered alignment " + str(err))
    # Decode and match full-size proxy and master points.
    for file in ("film-4k.mp4", "film-1080p.mp4"):
        b = cmd(
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            "3.4",
            "-i",
            candidate / "delivery" / file,
            "-frames:v",
            "1",
            "-vf",
            "scale=1280:720",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
            capture=True,
        )
        gray = np.frombuffer(b, "uint8").reshape(720, 1280)
        for fraction in (0.06, 0.44, 0.56, 0.94):
            x, y = round(fraction * 1280), round(0.46 * 720)
            require(gray[y - 6 : y + 6, x - 6 : x + 6].mean() > 190, "Delivery comparison offset")
    golden = read(ROOT / "tests/golden.json")
    for name, ref in golden["skyline"].items():
        with Image.open(candidate / "delivery" / name) as image:
            got = np.array(
                image.convert("L").resize((4, 4), Image.Resampling.BOX), dtype=int
            ).flatten()
            require(np.max(abs(got - ref)) <= 5, "Card tone or layout drift: " + name)
    print("PASS golden | eight card luminance grids")
    # Playwright and resource checks on the extracted bundle, without the work tree.
    from zipfile import ZipFile

    isolated = root / "extracted"
    with ZipFile(candidate / "delivery/practice.zip") as z:
        require(len(z.namelist()) == 6, "Extra practice assets")
        z.extractall(isolated)
    (isolated / "practice").rename(isolated / "delivery")
    (isolated / "qc").mkdir()
    cmd("node", ROOT / "scripts/test-viewer.cjs", isolated, 8, 6, 4)
    require(before == {p.name: sha(p) for p in media.iterdir()}, "Source changed")
    render = read(q / "codecs.json")
    if os.environ.get("BEAUTY_ENCODER") == "libx264":
        require(render == ["libx264"] * 2, "Expected software encodes")
    report = {
        "status": "PASS",
        "streams": read(q / "streams.json"),
        "encoders": render,
        "probe_error_px": err,
        "cards": [4, 4],
        "chapters": 6,
        "cut_alerts": read(q / "cut-alerts.json"),
        "requires_review": len(reasons),
        "extracted": True,
        "layers": len(read(q / "layers.json")),
        "samples": read(q / "film-4k-decode.json")["samples"],
        "native": not os.environ.get("BEAUTY_NUMPY") and native_available(),
    }
    dump(root / "smoke.json", report)
    print(
        "PASS smoke | registered targets", err, "| 4+4 cards | isolated ZIP |", render, flush=True
    )


def native_available():
    from engine.overlay import native

    return native is not None
