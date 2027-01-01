"""Real first-use regressions with generated, non-customer data."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

from engine import art, director, selects
from engine.paths import ROOT, dump, read, sha
from scripts.new_project import create


class SelectsTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "demo"
        self.rows = [
            dict(start=0.2, stop=1.4, text="如果脸型偏长，不要这样带。"),
            dict(start=2.8, stop=3.9, text="睁开眼后检查眼尾。"),
        ]
        self.index = {
            key: dict(
                id=key,
                kind="video",
                canvas=dict(aspect="9:16", fps=30),
                seconds=5,
                role_hint="原片候选",
                tracks=[dict(codec_type="audio", duration="4.97")],
            )
            for key in ("a", "b")
        }
        self.data = dict(media={"a": "a.mp4", "b": "b.mp4"}, schema=1)
        self.plan = dict(
            kind="tutorial",
            title="看位置",
            takes=[
                dict(
                    src="b",
                    start=2.4,
                    stop=4.4,
                    step="自测",
                    actions=[dict(label="示范", start=2.56, stop=4.3)],
                ),
                dict(src="a", start=0, stop=1.8, step="条件"),
            ],
        )

    def assemble(self):
        return selects.assemble(self.data, self.index, dict(a=self.rows, b=self.rows), self.plan)

    def test_original_clock_on_reorder(self):
        d = self.assemble()
        self.assertEqual((d["aspect"], d["fps"]), ("9:16", 30))
        self.assertEqual([v["at"] for v in d["voice"]], [0, 2])
        self.assertEqual(d["steps"][1]["at"], 2)
        self.assertEqual(d["cues"][0]["text"], self.rows[1]["text"])
        self.assertEqual(d["cues"][0]["start"], 2.8)
        self.assertEqual(d["actions"][0]["start"], 2.56)
        self.assertTrue(d["rough_cut"])

    def test_only_reference_is_never_a_default_camera(self):
        p = self.project
        create(p)
        dump(
            p / "notes/intake.json",
            dict(primary=None, files=[dict(id="a", role_hint="参考候选", original="demo.mp4")]),
        )
        previous = sha(p / "project.json")
        status = director.analyze(p, apply=True)
        self.assertFalse(status["assembly_available"])
        self.assertTrue(status["stops"])
        self.assertEqual(previous, sha(p / "project.json"))

    def test_guard_voice_clock(self):
        self.plan["takes"][0]["voice"] = "a"
        with self.assertRaisesRegex(ValueError, "入点"):
            self.assemble()
        self.plan["takes"][0]["voice_start"] = 0
        d = self.assemble()
        self.assertEqual(d["cues"][0]["text"], self.rows[0]["text"])
        self.assertEqual(d["voice"][0]["src"], "a")
        self.assertEqual(d["shots"][0]["src"], "b")

    def test_guard_gesture(self):
        self.plan["takes"][0]["actions"][0]["stop"] = 4.6
        with self.assertRaisesRegex(ValueError, "手法"):
            self.assemble()

    def test_half_sentence(self):
        self.plan["takes"][0]["start"] = 3
        with self.assertRaisesRegex(ValueError, "半句话"):
            self.assemble()

    def test_quiet_handles(self):
        wave = np.zeros((48000 * 4, 2), dtype=np.int16)
        f = self.root / "wave.wav"
        wavfile.write(f, 48000, wave)
        result = selects.pauses(f, self.rows, 25)
        self.assertLess(result[0]["out"], result[0]["in"])
        wave[:] = 3900
        wavfile.write(f, 48000, wave)
        self.assertFalse(selects.pauses(f, self.rows, 25))

    def test_auto_then_select_protect_revision(self):
        p = self.project
        create(p)
        cfg = read(p / "project.json")
        cfg.update(self.data)
        dump(p / "project.json", cfg)
        index = {"files": list(self.index.values()), "primary": "a", "confirm_camera": False}
        dump(p / "notes/intake.json", index)

        def analyze(base, name, speech=False, model=None):
            directory = p / "notes" / Path(name).stem
            directory.mkdir(exist_ok=True)
            if speech:
                dump(directory / "draft.json", self.rows)
                dump(directory / "listen-again.json", [])
            else:
                wavfile.write(
                    directory / "listen.wav", 48000, np.zeros((48000 * 5, 2), dtype=np.int16)
                )
            return directory

        with patch.object(director, "inspect", side_effect=analyze):
            r = director.analyze(p, apply=True)
            self.assertTrue(r["stops"])
            self.assertEqual(cfg, read(p / "project.json"))
            self.assertEqual(len(r["transcripts"]), 2)
            self.assertTrue(r["transcripts"]["a"]["practice_sources"])
            self.assertTrue(r["transcripts"]["a"]["quiet_handles"])
            director.analyze(p, camera="a", apply=True)
            rough = read(p / "project.json")
            director.analyze(p, camera="a", apply=True)
            self.assertEqual(rough, read(p / "project.json"))
            self.assertEqual(rough["shots"][0]["stop"], 149 / 30)
            dump(p / "notes/selects.json", self.plan)
            selects.conform(p, True)
            self.assertEqual(len(read(p / "project.json")["shots"]), 2)
            before = sha(p / "project.json")
            with self.assertRaisesRegex(ValueError, "保护"):
                selects.conform(p, True)
            self.assertEqual(before, sha(p / "project.json"))

    def test_step_typography_all_double_digits(self):
        s = read(ROOT / "profiles/calm-editorial-beauty/style.json")
        p = SimpleNamespace(
            style=s,
            base_style=s,
            duration=320,
            canvas=SimpleNamespace(size=(3840, 2160), vertical=False, fps=25),
            data=dict(steps=[dict(at=3 * i, label="眼妆") for i in range(100)], cues=[]),
            cues=[],
        )
        self.assertEqual(len(art.Layers(p).events), 100)
