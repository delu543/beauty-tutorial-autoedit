"""Prove a sub-second silent gesture survives detection and mis-edit checks without creator files."""

import subprocess

from engine.paths import ROOT, cmd, read, require, dump, probe


def run(folder):
    folder.mkdir(parents=True, exist_ok=False)
    f = folder / "camera.mp4"
    # The second bar changes between contact sheets. The rest of the camera is perfectly still.
    cmd(
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=0x695550:d=6:s=640x360:r=25,drawbox=x=324:y=175:w=22:h=19:t=fill:c=white:enable='between(t,2.32,2.55)+between(t,2.8,3.27)'",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=347:sample_rate=48000:duration=6",
        "-af",
        r"volume=0:enable='between(t,1.5,4.2)',afade=t=in:d=0.16,afade=t=out:st=5.72:d=0.25",
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        f,
    )
    p = folder / "work"
    cli = ROOT / "scripts/beauty"

    def call(action, *args):
        cmd(cli, action, p, *args, cwd=folder)

    call("intake", f)
    call("direct")
    analysis = read(p / "notes/direction.json")
    key = analysis["camera"]
    trace = read(p / "notes" / (key + "-source") / "motion.json")
    require(
        any(2.2 <= t["peak"] <= 3.4 for t in trace["events"]), "Missed visual movement"
    )
    call("look", key, "2", "3.8", "--hz", "25")
    require(len(list((p / "notes/looks").glob("*.jpg"))) == 3, "Source grid page count")
    d = read(p / "project.json")
    d.update(
        kind="tutorial",
        title="模拟手法测试",
        timing="output",
        end_fade=0,
        voice=[dict(id="v", src=key, start=0, stop=6, at=0)],
        cues=[
            dict(clip="v", start=0.1, stop=1.3, text="位置演示"),
            dict(clip="v", start=4.5, stop=5.6, text="远看"),
        ],
        shots=[dict(src=key, start=0, stop=2), dict(src=key, start=4, stop=6)],
        actions=[dict(src=key, label="测试前导", start=0.25, stop=0.75)],
    )
    # A speech gap without a registered gesture. The bad candidate must be triaged before rendering.
    d["voice"] = [
        dict(id="v", src=key, start=0, stop=2, at=0),
        dict(id="t", src=key, start=4, stop=6, at=2),
    ]
    d["cues"][1]["clip"] = "t"
    dump(p / "project.json", d)
    call("audit")
    report = read(p / "notes/director-audit.json")
    require(
        any(q.get("code") == "cut" and q["motion"] for q in report["items"]),
        "A cut across moving content was ignored",
    )
    require(report["blockers"], "An unregistered gesture could be released")
    dump(folder / "omission.json", report)
    wrong = read(p / "project.json")
    d["shots"] = [dict(src=key, start=0, stop=6)]
    d["actions"] = [dict(src=key, label="完整两次接触", start=2.1, stop=3.6)]
    d["voice"] = [dict(id="v", src=key, start=0, stop=6, at=0)]
    d["cues"][1]["clip"] = "v"
    dump(p / "project.json", d)
    call("protect")
    dump(p / "project.json", wrong)
    attempt = subprocess.run(
        [cli, "audit", p], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    require(
        attempt.returncode and "已保护手法" in attempt.stderr,
        "Independent protection missed a dropped mark",
    )
    dump(p / "project.json", d)
    call("audit")
    require(
        not read(p / "notes/director-audit.json")["blockers"],
        "Registered action still blocked",
    )
    call("study", "--motion")
    gallery = next((p / "notes/atlas").glob("*-film-all"))
    videos = sorted(gallery.glob("*.mp4"))
    require(len(videos) == 9, "Missing study cases")
    for video in videos:
        streams = probe(video)["streams"]
        require(
            len(streams) == 1
            and streams[0]["codec_name"] == "h264"
            and int(streams[0]["nb_frames"]) == 80,
            "Bad study render",
        )
    call("render", "demo")
    call("verify", "demo")
    reject = subprocess.run(
        [cli, "deliver", p, "demo"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    require(
        reject.returncode and "尚未完成逐项审片" in reject.stderr,
        "An unreviewed candidate was handed off",
    )
    out = p / "runs/demo/qc"
    require(
        read(out / "review-template.json")["schema"] == 2
        and not (out / "handoff.json").exists(),
        "Unexpected handoff",
    )
    dump(
        folder / "results.json",
        dict(
            movement=trace["events"],
            rejected_unmarked=True,
            review_pending=True,
            cases=len(videos),
            frames=read(out / "film-4k-decode.json")["frames"],
        ),
    )
    print(
        "PASS director | detected silent movement, rejected recut, 9 local studies, no unsigned delivery"
    )
