"""No customer media. Creator state, runtime and project are independent."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine import music, preferences
from engine.art import Layers
from engine.canvas import Canvas, suggest
from engine.cards import wrap_note
from engine.color import HLG, PQ, classify, conversion
from engine.paths import dump, read, sha
from engine.preview import audio_id, position
from engine.project import Project
from engine.style import validate
from engine.timeline import map_clocks
from scripts.new_project import create
from scripts.release_audit import inspect
from tools.check_actions import audit


class Studio(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        patcher = patch.dict(os.environ, BEAUTY_CREATOR_HOME=str(self.root / ".creator"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dest = create(self.root / "project", example=True)
        self.p = Project(self.dest)
        self.d = self.p.data
        self.p.source = lambda *x, **y: None

    def test_tune_does_not_mutate_base(self):
        before = sha(self.dest / "profile/style.json")
        preferences.tune(
            self.dest,
            dict(hero=False, mist_opacity=0.2, subtitle_scale=0.87, chapter_seconds=4, push=0.017),
        )
        preferences.tune(self.dest, dict(mist_opacity=0.31), "layers:1")
        p = Project(self.dest)
        p.source = self.p.source
        p.compile()
        old = p.create_run("first")
        self.assertNotIn("hero", p.data)
        self.assertEqual(p.data["steps"][0]["duration"], 4)
        self.assertAlmostEqual(p.shots[0]["push"], 0.017)
        self.assertEqual(p.style["marks"]["mist_opacity"], 0.2)
        self.assertEqual(sha(self.dest / "profile/style.json"), before)
        self.assertEqual(read(old / "work/base-style.json"), read(self.dest / "profile/style.json"))
        self.assertEqual(read(old / "work/style.json"), p.style)
        preferences.tune(self.dest, None, undo=True)
        self.assertNotIn("style_overrides", Project(self.dest).data["layers"][0])
        self.assertEqual(
            Project(self.dest, "first").data["layers"][0]["style_overrides"]["mist_opacity"], 0.31
        )

    def test_protected_fields(self):
        for invalid in (
            {"edge_limit": -1},
            {"audio": {}},
            {"marks": {}},
            {"palette": {}},
            {"hero": 1},
            {"subtitle_scale": 1.4},
            {"subtitle_y": 0.98},
            {"mist_opacity": 0.8},
            {"push": 0.041},
            {"chapter_seconds": 0.2},
            {"push": float("nan")},
            {"subtitle_scale": True},
        ):
            with self.assertRaises(ValueError):
                validate(invalid)
        with self.assertRaises(ValueError):
            preferences.tune(self.dest, {"hero": True}, "shots:1")

    def test_zero_and_essential_notes(self):
        self.d["layers"][-2]["essential"] = True
        self.d["style_overrides"] = dict(
            mist_opacity=0, notes="minimal", hero=False, chapter_seconds=0
        )
        types = [l["kind"] for l in Layers(self.p.compile()).rects]
        self.assertIn("note", types)
        for tag in ("mist", "hero", "chapter"):
            self.assertNotIn(tag, types)

    def test_memory_scopes_and_snapshot(self):
        with self.assertRaises(ValueError):
            preferences.update("all", {"hero": False}, False)
        self.assertFalse(preferences.home().exists())
        preferences.update("all", dict(hero=False, subtitle_scale=0.92), True)
        preferences.update("talk", dict(subtitle_scale=1.1, pace="gentle", keep_phrases=True), True)
        new = create(self.root / "next")
        data = read(new / "project.json")
        data["kind"] = "talk"
        dump(new / "project.json", data)
        p = Project(new)
        self.assertEqual(p.values, {"hero": False, "subtitle_scale": 1.1})
        self.assertEqual(p.direction["pace"], "gentle")
        preferences.update("all", None, True, undo=True)
        self.assertNotIn("talk", preferences.load())
        self.assertEqual(Project(new).values, p.values)
        self.assertEqual(Project(self.dest).values, {})
        dump(new / "profile/preferences.json", {})
        with self.assertRaisesRegex(ValueError, "snapshot"):
            Project(new)

    def test_privacy(self):
        for name in (
            "engine/.creator/file.json",
            "references/library.json",
            "tests/preferences.json",
        ):
            self.assertTrue(inspect(name, b"{}", [], "100644"))
        (self.root / ".git").mkdir()
        with self.assertRaisesRegex(ValueError, "outside Git"):
            preferences.load()

    def test_talk(self):
        self.d.update(kind="talk", demonstration=False, delivery=dict(cards=False, practice=False))
        del self.d["actions"], self.d["cards"], self.d["chapters"]
        self.p.compile()
        self.assertEqual(self.p.action_report, [])
        self.assertFalse(self.p.practice or self.p.cards)
        self.assertTrue(self.p.cues)

    def test_no_action_bypass(self):
        self.d.update(actions=[], kind="talk")
        with self.assertRaisesRegex(ValueError, "demonstration"):
            self.p.compile()

    def test_delivery_flags(self):
        self.d["delivery"] = {"practice": False}
        self.p.compile()
        self.assertTrue(self.p.cards and not self.p.practice)
        self.assertEqual(self.d["chapters"], [])

    def test_guide_only(self):
        self.d["delivery"] = {"cards": False, "practice": True}
        self.d["chapters"] = [dict(start=0, end=8, label="示范", guide=["标题", "手法", "边界"])]
        self.p.compile()
        self.assertTrue(self.p.practice and not self.p.cards)

    def test_no_empty_requested_delivery(self):
        self.d.update(delivery={"practice": True}, chapters=[])
        with self.assertRaises(ValueError):
            self.p.compile()

    def test_speed_overlap_denied_even_when_duplicated(self):
        self.d["shots"].append(dict(self.d["shots"][1], role="transition", speed=1.3))
        with self.assertRaisesRegex(ValueError, "protected"):
            self.p.compile()

    def test_source_aliases(self):
        self.d["media"]["alias"] = self.d["media"]["main"]
        dump(self.dest / "project.json", self.d)
        self.d["shots"][1].update(src="alias", role="transition", speed=1.25)
        with self.assertRaisesRegex(ValueError, "protected"):
            map_clocks(self.d, 25)

    def test_transition_guard(self):
        for patch_ in (
            {"speed": 1.4},
            {"speed": 1.81, "role": "transition"},
            {"speed": 1.1, "role": "transition"},
            {"reverse": True},
        ):
            with self.assertRaises(ValueError):
                map_clocks(dict(shots=[dict(src="cam", start=0, stop=2, **patch_)], voice=[]), 30)
        self.d["voice"][0]["src"] = "main"
        self.d["shots"][0].update(role="transition", speed=1.4)
        with self.assertRaisesRegex(ValueError, "synchronized"):
            self.p.compile()

    def test_audit_retime(self):
        cuts = [
            dict(src="a", start=0, stop=3, speed=1.5, role="transition"),
            dict(src="a", start=3, stop=5),
        ]
        actions = [dict(src="a", start=3.1, stop=4.8, label="示范")]
        self.assertEqual(audit(dict(fps=30, cuts=cuts), actions)[0]["full"], [[2.1, 3.8]])
        with self.assertRaises(ValueError):
            audit(dict(fps=30, cuts=cuts), [dict(actions[0], start=2.9)])

    def test_timing_map(self):
        self.d["shots"][0].update(role="transition", speed=1.6)
        self.d["voice"][0]["stop"] = 2.6
        self.d["cues"][1]["stop"] = 2.58
        self.p.compile()
        self.assertEqual(self.p.frames, 185)
        self.assertEqual(self.p.cues[-1][0], 6.36)
        self.assertEqual(self.p.action_report[0]["full"], [[1.16, 2.32]])
        self.assertAlmostEqual(self.d["cards"][0]["at"], 1.56)
        self.assertAlmostEqual(self.d["chapters"][-1]["end"], 7.4)
        self.assertAlmostEqual(self.d["layers"][0]["span"][0], 1)
        self.assertAlmostEqual(self.d["music"][0]["stop"], 7.4)
        self.assertAlmostEqual(self.d["voice"][1]["stop"], 8)
        self.assertAlmostEqual(self.d["voice"][1]["at"], 2.6)

    def test_speed_never_trims_voice(self):
        self.d["shots"][0].update(role="transition", speed=1.6)
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.p.compile()

    def test_portrait_and_rotation(self):
        self.assertEqual(Canvas("9:16", 30).at(1920), (1080, 1920))
        track = dict(
            width=1920,
            height=1080,
            avg_frame_rate="30000/1001",
            r_frame_rate="60/1",
            side_data_list=[dict(rotation=-90)],
        )
        estimate = suggest(track)
        self.assertEqual((estimate["aspect"], estimate["fps"]), ("9:16", 30))
        self.assertTrue(estimate["variable_rate_hint"])
        self.d.update(fps=30, aspect="9:16")
        self.p.compile()
        self.assertEqual(self.p.frames, 240)
        with self.assertRaisesRegex(ValueError, "Arrow too long"):
            Layers(self.p)
        self.p.data["layers"][1]["to"] = [0.67, 0.6]
        layers = Layers(self.p)
        for r in layers.rects:
            if r["kind"] == "sub":
                x, _, end, y = r["rect"]
                self.assertLessEqual(abs(x + end - 2160), 1)
                self.assertLess(y, 0.88 * 3840)

    def test_true_hdr_gates(self):
        self.assertEqual(classify({}), "sdr")
        self.assertEqual(classify(dict(pix_fmt="yuv420p10le", color_transfer="bt709")), "sdr")
        for transfer in (HLG, PQ):
            self.assertIn("tonemap=", conversion(dict(color_transfer=transfer)))
        tag = dict(dv_profile=8, dv_bl_signal_compatibility_id=4)
        self.assertEqual(classify(dict(color_transfer=HLG, side_data_list=[tag])), "dv8.4-hlg")
        for bad in (
            dict(dv_profile=5),
            dict(tag, bl_present_flag=0),
            dict(tag, dv_bl_signal_compatibility_id=1),
        ):
            with self.assertRaises(ValueError):
                classify(dict(color_transfer=HLG, side_data_list=[bad]))
        with self.assertRaises(ValueError):
            conversion(dict(color_transfer=HLG, color_primaries="bt709"))

    def test_chinese_line_break(self):
        line = "确认工具离开后的边界。"
        parts = wrap_note(line)
        self.assertEqual("".join(parts), line)
        self.assertTrue(all(1 < len(p) <= 10 and p[0] != "。" for p in parts))

    def test_two_undos(self):
        preferences.update("all", dict(hero=False), True)
        preferences.update("all", dict(push=0.012), True)
        preferences.update("all", None, True, True)
        self.assertEqual(preferences.load(), {"all": {"hero": False}})
        preferences.update("all", None, True, True)
        self.assertEqual(preferences.load(), {})

    def test_incomplete_hdr(self):
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            classify({"color_space": "bt2020nc"})

    def test_preview_times(self):
        self.assertEqual(position("1:20"), 80)
        self.assertEqual(position("00:01:20.12"), 80.12)
        for v in ("-2", "1:60", "nan", "inf", "0:1:2:3"):
            with self.assertRaises(ValueError):
                position(v)

    def test_audio_cache(self):
        self.p.compile()
        for path in self.p.media.values():
            path.write_bytes(b"a")
        token = audio_id(self.p)
        self.d["style_overrides"]["subtitle_scale"] = 0.95
        self.assertEqual(token, audio_id(self.p))
        self.d["voice"][0]["stop"] = 2
        self.assertNotEqual(token, audio_id(self.p))
        self.d["voice"][0]["stop"] = 3.2
        self.p.media["mic"].write_bytes(b"new")
        self.assertNotEqual(token, audio_id(self.p))

    def test_rights_gate(self):
        path, folder = music.files()
        file = folder / "test.wav"
        file.write_bytes(b"test fixture")
        with patch.object(
            music,
            "probe",
            return_value={"streams": [{"codec_type": "audio"}], "format": {"duration": "10"}},
        ):
            args = ["light", "test.wav", "demo", ["demo"], "柔和", None]
            with self.assertRaises(ValueError):
                music.register(*args, False)
            with self.assertRaises(ValueError):
                music.register(*args[:-1], "2000-01-01", True)
            music.register(*args, True)
        self.assertFalse(list(music.select("other")))
        self.assertFalse(list(music.select("demo", "快")))
        key, src, info = next(music.select("demo", "柔和"))
        clip = dict(src="bed_demo", clearance=dict(record=info, id=key, platform="demo"))
        music.verify_clip(src, clip, "demo")
        file.write_bytes(b"changed")
        self.assertFalse(list(music.select("demo")))
        with self.assertRaises(ValueError):
            music.verify_clip(src, clip, "demo")
        file.write_bytes(b"test fixture")
        music.revoke(key, True)
        with self.assertRaises(ValueError):
            music.verify_clip(src, clip, "demo")
        self.assertEqual(json.loads(path.read_text())[key]["authorized"], False)
