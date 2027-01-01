"""Synthetic-only failure and contract tests for the viewing pass."""

from copy import deepcopy
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from types import SimpleNamespace

import numpy as np

from engine import atlas, editorial as e, motion
from engine.paths import dump, read, sha


class Motion(unittest.TestCase):
    def test_short_gesture(self):
        # Both two-second samples are identical. An intervening tap lasts three samples.
        x = np.zeros((49, 96, 160), dtype=np.uint8)
        x[19:22, 13:23, 90:104] = 200
        trace = motion.peaks(BytesIO(x.tobytes()))
        self.assertEqual(trace["samples"], 49)
        self.assertTrue(trace["events"])
        rows = [dict(start=0, stop=4, words=[[0, 0.8, "看"], [2.4, 4, "停止"]])]
        windows = motion.camera(trace, rows, 4)["motion_in_gaps"]
        self.assertEqual(windows[0]["span"], [0.8, 2.4])
        self.assertTrue(1.45 < windows[0]["at"][0] < 2)
        self.assertFalse(motion.peaks(BytesIO(x[:18].tobytes()))["events"])

    def test_idle_and_ends(self):
        self.assertEqual(motion.gaps([], 4), [[0, 4]])
        self.assertEqual(motion.gaps([dict(start=1, stop=2)], 3), [[0, 1], [2, 3]])
        self.assertEqual(
            motion.complement([(4, 8), (0, 1), (2, 6)], 9), [[1, 2], [8, 9]]
        )

    def test_source_truth_survives_recut(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "camera.txt"
            path.write_text("only a synthetic stub")
            f = root / "project.json"
            dump(f, {})
            mark = dict(src="c", start=1, stop=2, label="标记")
            p = SimpleNamespace(
                media={"c": path},
                base=root,
                loaded_hash=sha(f),
                file=f,
                data={"actions": [mark]},
                canvas=SimpleNamespace(fps=25),
                duration=4,
                replay=False,
            )
            motion.register(p)
            self.assertEqual(read(motion.guard_path(p))["actions"], [mark])
            shot = [dict(src="c", start=0, stop=4)]
            motion.protect(p, shot)
            with self.assertRaises(ValueError):
                motion.protect(p, [dict(src="c", start=2.2, stop=4)])
            p.data["actions"] = []
            with self.assertRaises(ValueError):
                motion.protect(p, shot)
            p.data["actions"] = [dict(mark, origin="suggested")]
            with self.assertRaises(ValueError):
                motion.register(p)
            p.data["actions"] = [dict(mark, start=0.8)]
            motion.register(p, "回看发现左侧落点更早")
            self.assertEqual(len(list((root / "notes/history").glob("*.json"))), 1)
            path.write_text("replaced")
            with self.assertRaises(ValueError):
                motion.protect(p, shot)

    def test_data_less_library(self):
        self.assertIn("lesson", [s["id"] for s in atlas.recommend("", "course")])
        self.assertIn(
            "reveal", [s["id"] for s in atlas.recommend("眼头眼距", "tutorial")]
        )
        self.assertGreaterEqual(len(atlas.cases()), 9)
        for k, r in atlas.cases().items():
            self.assertEqual(r["id"], k)
            self.assertNotEqual(r["weak"], r["strong"])
            self.assertTrue(r["beats"] and r["exception"] and r["check"])


class Signoff(unittest.TestCase):
    def setUp(self):
        self.report = dict(
            schema=2,
            duration=8,
            rough=False,
            items=[
                dict(
                    id="Q1",
                    code="silent",
                    source="cam",
                    windows=[dict(span=[7.5, 8.2])],
                ),
                dict(id="Q2", code="cut"),
            ],
            action_output=[
                dict(src="cam", source=[7, 9], output=[2, 4]),
                dict(src="cam2", source=[7, 9], output=[5, 7]),
            ],
            blockers=[],
        )
        self.form = e.template(self.report, "test")
        self.form.update(
            role="agent",
            reviewer="unit-test-only",
            notes="纯模拟样例的结构用例，无真实验收",
            **{k: True for k in e.FIELDS},
        )
        self.form["decisions"] = {
            "Q1": dict(
                status="pass",
                finding="protected",
                at=3,
                evidence="示意标记完整经过中心，连续退回原处",
            ),
            "Q2": dict(
                status="pass", finding="idle", evidence="模拟空白区间没有出现移动标记"
            ),
        }
        for k, entry in self.form["director"].items():
            entry.update(at=1, evidence=k + " 模拟输入专用的结构测试描述")
        self.form["director"]["reference"]["case"] = "silence"

    def test_verified_structure(self):
        self.assertTrue(e.acceptance(self.form, self.report))

    def test_unrelated_gesture_cannot_pass(self):
        for at in [2.1, 3.2, 6]:
            check = deepcopy(self.form)
            check["decisions"]["Q1"]["at"] = at
            with self.assertRaisesRegex(ValueError, "本段"):
                e.acceptance(check, self.report)
        q = self.report["items"][0]
        q.update(code="gesture", spoken=[[1, 2], [2.8, 3.3]])
        self.assertTrue(e.acceptance(self.form, self.report))
        q.update(spoken=[[4, 5]])
        with self.assertRaisesRegex(ValueError, "本段"):
            e.acceptance(self.form, self.report)
        self.form["decisions"]["Q1"]["finding"] = "covered"
        self.assertTrue(e.acceptance(self.form, self.report))

    def test_no_form_for_shortcuts(self):
        for state in ["pending", "revise", "uncertain", True, None]:
            obj = deepcopy(self.form)
            obj["decisions"]["Q1"]["status"] = state
            with self.assertRaises(ValueError):
                e.acceptance(obj, self.report)
        for text in [
            "这个问题尚未解决，不可交付",
            "仍需返工，请重新选择这个参考点",
            "没有解决，不能交付",
            "Q1 这是一个 pending issue",
        ]:
            obj = deepcopy(self.form)
            obj["decisions"]["Q1"]["evidence"] = text
            with self.assertRaises(ValueError):
                e.acceptance(obj, self.report)
        for key, value in [("at", 7), ("finding", "none"), ("at", float("nan"))]:
            obj = deepcopy(self.form)
            obj["decisions"]["Q1"][key] = value
            with self.assertRaises(ValueError):
                e.acceptance(obj, self.report)
        for key, value in [
            ("director", {}),
            ("role", "auto"),
            ("normal_speed_listening", False),
        ]:
            with self.assertRaises(ValueError):
                e.acceptance(dict(self.form, **{key: value}), self.report)
        for report in [
            dict(self.report, rough=True),
            dict(self.report, blockers=["缺动作"]),
        ]:
            with self.assertRaises(ValueError):
                e.acceptance(self.form, report)

    def test_repetition_and_invalid_reference(self):
        obj = deepcopy(self.form)
        obj["decisions"]["Q2"]["evidence"] = "Q02 " + obj["decisions"]["Q1"]["evidence"]
        with self.assertRaises(ValueError):
            e.acceptance(obj, self.report)
        self.form["director"]["reference"]["case"] = "invented"
        with self.assertRaises(ValueError):
            e.acceptance(self.form, self.report)


class LocalAssets(unittest.TestCase):
    def test_explicit_scope_and_changed_file(self):
        from engine import shelf
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / "dummy.mp4"
            path.write_bytes(b"not a real sample")

            def add(ok):
                shelf.save("demo", path, 1, 3, "mist", "看清短暂落点", ok)

            with (
                patch.object(shelf, "home", return_value=root / "private"),
                patch.object(
                    shelf,
                    "probe",
                    return_value=dict(streams=[dict(codec_type="video", duration="4")]),
                ),
            ):
                with self.assertRaises(ValueError):
                    add(False)
                add(True)
                self.assertNotIn("path", shelf.list_cases()["demo"])
                self.assertEqual(shelf.locate("demo")["path"], str(path))
                with self.assertRaises(ValueError):
                    add(True)
                path.write_bytes(b"another file")
                with self.assertRaises(ValueError):
                    shelf.locate("demo")
                with self.assertRaises(ValueError):
                    shelf.revoke("demo", False)
                shelf.revoke("demo", True)
                self.assertFalse(shelf.list_cases())
                self.assertTrue(path.exists())

    def test_newest_is_not_last_handoff(self):
        from scripts import client
        from unittest.mock import patch
        from contextlib import redirect_stdout
        import json, io, os, sys

        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            root = home / "BeautyProjects/p"
            for i, name in enumerate(["first", "recent"]):
                r = root / "runs" / name
                (r / "qc").mkdir(parents=True)
                (r / "work").mkdir()
                dump(root / "project.json", dict(title="demo"))
                dump(root / "engine-lock.json", dict(version="1.4.0"))
                dump(r / "qc/evidence.json", {"test": True})
                if i == 0:
                    dump(r / "qc/review.json", {})
                    dump(r / "work/episode.json", {})
                    dump(
                        r / "qc/handoff.json",
                        dict(
                            candidate=sha(r / "qc/evidence.json"),
                            review=sha(r / "qc/review.json"),
                            episode=sha(r / "work/episode.json"),
                        ),
                    )
                os.utime(r, (1000 + i, 1000 + i))
            with (
                patch.object(Path, "home", return_value=home),
                patch.object(sys, "argv", ["client.py", "recent"]),
            ):

                def listing():
                    b = io.StringIO()
                    with redirect_stdout(b):
                        client.main()
                    return json.loads(b.getvalue())[0]

                x = listing()
                self.assertEqual(
                    (x["run"], x["last_handoff"], x["run_state"]),
                    ("recent", "first", "candidate"),
                )
                dump(root / "runs/first/qc/review.json", dict(edited=True))
                self.assertIsNone(listing()["last_handoff"])

    def test_missing_pinned_tool_repaired(self):
        from scripts import client
        from engine.paths import ROOT, read
        from unittest.mock import patch
        import os

        with TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_CACHE_HOME=tmp):
            v = read(ROOT / "package.json")["version"]
            c = (
                Path(tmp)
                / client.NAME
                / (v + "-" + os.uname().sysname + "-" + os.uname().machine)
            )
            for key in [
                "venv/bin/python",
                "toolchain/ffmpeg",
                "toolchain/ffprobe",
                "toolchain/node",
                "node/node_modules/playwright/package.json",
                *[
                    "asr/" + x
                    for x in read(ROOT / "licenses/transcription.json")["sha256"]
                ],
                *[f"fonts/{f}.ttf" for f in ("book", "grotesk", "serif", "sans")],
            ]:
                (c / key).parent.mkdir(parents=True, exist_ok=True)
                (c / key).touch(mode=0o700)
            self.assertFalse(client.runtime_missing(ROOT))
            (c / "toolchain/node").chmod(0o600)
            self.assertTrue(client.runtime_missing(ROOT))

    def test_polarity_must_stay_with_condition(self):
        self.assertTrue(e.cue_issues("油皮要，干皮不要", "油皮不要，干皮要"))
