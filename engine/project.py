"""Compile an edit list into frame-exact picture, dialogue and practice tracks."""

import math
import re
import shutil
from pathlib import Path

from tools.check_actions import audit

from .paths import FPS, ROOT, dump, external, fmt, probe, read, require, sha, within


def sec(value):
    require(
        type(value) in (int, float) and math.isfinite(value) and value >= 0,
        f"Invalid time {value}",
    )
    return value


def frame(value):
    f = sec(value) * FPS
    require(abs(f - round(f)) < 1e-5, f"Picture cut must be on a 1/{FPS} frame: {value}")
    return round(f)


def unit(point):
    require(len(point) == 2 and all(0 <= v <= 1 for v in point), "Expected normalized [x,y]")
    return point


def identifier(name):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name), "Use a simple ID")
    return name


def captions(cues):
    return "".join(
        f"{i}\n{fmt(start)} --> {fmt(stop)}\n{text}\n\n"
        for i, (start, stop, text) in enumerate(cues, 1)
    )


class Project:
    def __init__(self, directory, snapshot=None):
        self.base = external(directory)
        lock = within(self.base, "engine-lock.json")
        if lock.is_file():
            require(
                read(lock)["manifest"] == sha(ROOT / "release.json"),
                "Different engine. Use scripts/client.py resume with this project.",
            )
        history = within(self.run_path(snapshot), "work") if snapshot else None
        self.file = (
            within(history, "episode.json") if history else within(self.base, "project.json")
        )
        self.data = d = read(self.file)
        path = (
            within(history, "style.json") if history else within(self.base, "profile/style.json")
        )
        self.style = s = read(path)
        require(
            d["schema"] == s["schema"] == 1 and d["fps"] == s["delivery"]["fps"] == FPS,
            "Incompatible schema/fps",
        )
        require(
            d["profile"] == dict(id=s["id"], version=s["version"], sha256=sha(path)),
            "Profile snapshot changed. Create a new project/version for a changed profile.",
        )
        self.inputs = within(self.base, "inputs")
        require(
            all(
                isinstance(file, str)
                and not Path(file).is_absolute()
                and ".." not in Path(file).parts
                for file in d["media"].values()
            ),
            "Use only relative project media paths",
        )
        self.media = {identifier(k): within(self.inputs, file) for k, file in d["media"].items()}
        self._probes = {}
        self.shots = []
        self.cues = []
        self.style_file = path

    def source(self, key, stream="video", end=None):
        p = self.media[key]
        require(p.is_file(), "Missing input: " + p.name)
        if key not in self._probes:
            self._probes[key] = probe(p)
        rec = self._probes[key]
        track = next((t for t in rec["streams"] if t["codec_type"] == stream), None)
        require(track is not None, f"{key}: missing {stream} stream")
        if stream == "video":
            require(
                track.get("color_transfer") not in ("smpte2084", "arib-std-b67"),
                "HDR requires approved SDR conversion before rendering",
            )
        if end is not None:
            total = float(track.get("duration", rec["format"].get("duration", "inf")))
            require(end <= total + 0.001, f"{key}: time past source duration")
        return p

    def compile(self):
        d, s = self.data, self.style
        require(
            d["title"].strip() and d["shots"] and d["voice"], "Need title, shots and voice first"
        )
        self.shots = []
        self.cues = []
        cursor = 0
        continuous = []
        for shot in d["shots"]:
            m = dict(shot, at=cursor / FPS)
            require(("src" in m) != ("board" in m), "Choose one source or board")
            if "src" in m:
                n = frame(m["stop"]) - frame(m["start"])
                self.source(m["src"], end=m["stop"])
                require(
                    m.get("speed", 1) == 1 and not m.get("reverse"), "Only normal speed supported"
                )
                g = m.get("grade", {})
                require(
                    0.64 <= g.get("gamma", 1) <= 1.15
                    and len(g.get("balance", [0] * 3)) == 3
                    and all(abs(x) <= 4 for x in g.get("balance", [])),
                    "Review skin-preserving correction",
                )
                unit(m.get("focus", [0.5, 0.5]))
                require(1 <= m.get("zoom", 1) <= 6, "Invalid crop")
            else:
                n = frame(m["duration"])
                require(m["board"] in d["boards"], "Unknown board")
            require(
                n > 0 and abs(m.get("push", 0)) <= s["motion"]["max_push"],
                "Shot length or motion out of bounds",
            )
            fade = frame(m.get("dissolve", 0))
            require(fade < n and (not fade or self.shots), "Dissolve crosses shot boundary")
            # A transitioned start is not a fully visible original action.
            if "board" in m or fade:
                continuous.append(
                    dict(src=":insert", start=0, stop=(n if "board" in m else fade) / FPS)
                )
            if "src" in m:
                continuous.append(
                    dict(src=m["src"], start=m["start"] + fade / FPS, stop=m["stop"])
                )
            cursor += n
            m.update(frames=n, end=cursor / FPS)
            self.shots.append(m)
        self.duration = cursor / FPS
        require(sec(d.get("end_fade", 0.28)) <= self.duration, "Invalid end fade")
        for zone in d.get("protect", []):
            x, y, r, b = zone["rect"]
            lo, hi = zone["span"]
            require(
                0 <= x < r <= 1 and 0 <= y < b <= 1 and 0 <= lo < hi <= self.duration,
                "Bad protected region",
            )
        self.frames = cursor
        self.action_report = audit(dict(cuts=continuous, fps=FPS), d["actions"])
        require(
            all(x["status"] == "continuous" for x in self.action_report),
            "Interrupted or missing action: "
            + str([x["label"] for x in self.action_report if x["status"] != "continuous"]),
        )
        ids = {}
        for key in ("voice", "music"):
            last = 0
            for clip in d.get(key, []):
                a, b, t = map(sec, (clip["start"], clip["stop"], clip["at"]))
                require(a < b and t + b - a <= self.duration + 0.000001, "Audio outside timeline")
                self.source(clip["src"], "audio", b)
                if key == "voice":
                    require(
                        clip["id"] not in ids and t >= last - 1e-7,
                        "Overlapping voice or duplicate ID",
                    )
                    ids[clip["id"]] = clip
                    last = t + b - a
                else:
                    require(
                        clip.get("authorized") is True,
                        "Confirm the music license for this project",
                    )
        for cue in d["cues"]:
            c = ids[cue["clip"]]
            a, b = sec(cue["start"]), sec(cue["stop"])
            require(c["start"] <= a < b <= c["stop"], "Cue outside its audio clip")
            lo, hi = [round(FPS * (c["at"] + v - c["start"])) / FPS for v in (a, b)]
            require(
                hi > lo and (not self.cues or lo >= self.cues[-1][1]),
                "Overlapping or empty subtitles",
            )
            txt = cue["text"].strip()
            require(txt and "\n" not in txt and "-->" not in txt, "Split into single-line cues")
            self.cues.append((lo, hi, txt))
        require(self.cues and d["cards"] and d["chapters"], "Missing subtitles, cards or chapters")
        for item in d["cards"]:
            require(
                0 <= item["at"] < self.duration and 1 <= len(item["rows"]) <= 4,
                "Card time or row count",
            )
        end = 0
        for i, c in enumerate(d["chapters"]):
            require(
                abs(c["start"] - end) < 0.001 and end < c["end"] <= self.duration,
                "Chapter gap/overlap",
            )
            require(
                1 <= c.get("card", 0) <= len(d["cards"])
                or ("card" not in c and len(c["guide"]) == 3),
                "Guide or card required",
            )
            end = c["end"]
        require(abs(end - self.duration) < 0.001, "Chapters must cover the film")
        require(
            any("card" in c and c["end"] - c["start"] > 0.6 for c in d["chapters"]),
            "Include a playable chapter with a card",
        )
        return self

    def provenance(self, run):
        return dict(
            release=sha(ROOT / "release.json"),
            episode=sha(run / "work/episode.json"),
            style=sha(run / "work/style.json"),
            sources={k: sha(v) for k, v in self.media.items()},
        )

    def run_path(self, name):
        return within(self.base, "runs/" + identifier(name))

    def create_run(self, name):
        out = self.run_path(name)
        out.mkdir(parents=True, exist_ok=False, mode=0o700)
        for folder in ("qc", "delivery", "work"):
            (out / folder).mkdir(mode=0o700)
        dump(out / "work/episode.json", self.data)
        shutil.copyfile(self.style_file, out / "work/style.json")
        dump(out / "qc/actions.json", self.action_report)
        dump(
            out / "qc/timeline.json",
            dict(frames=self.frames, duration=self.duration, shots=self.shots, cues=self.cues),
        )
        (out / "delivery/film.srt").write_text(captions(self.cues), encoding="utf-8")
        return out
