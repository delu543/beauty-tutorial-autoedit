"""Regression checks use no personal content or local workstation services."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from engine.art import Layers, flower, marker
from engine.audio import edges, eq, limit
from engine.boards import registration
from engine.ingest import StableFilter
from engine.overlay import blend
from engine.paths import ROOT, dump, read, sha, within
from engine.picture import grade
from engine.practice import encode
from engine.project import Project
from scripts.new_project import create
from scripts.release_audit import inspect


class StudioTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / "project"
        create(self.dest, example=True)
        self.p = Project(self.dest)
        self.p.source = lambda *a, **kw: None
        self.d = self.p.data

    def test_golden(self):
        g = read(ROOT / "tests/golden.json")
        self.assertEqual(sha(self.dest / "profile/style.json"), g["style_sha256"])
        self.assertEqual(sha(ROOT / "assets/diagram.json"), g["linework_sha256"])

    def test_paths(self):
        with self.assertRaises(ValueError):
            within(self.dest, "../escape")
        (self.dest / "inputs/x").symlink_to(self.dest.parent)
        with self.assertRaises(ValueError):
            within(self.dest / "inputs", "x/y")
        with self.assertRaises(FileExistsError):
            create(self.dest)

    def test_recut(self):
        self.p.compile().create_run("old")
        old_title = self.d["title"]
        self.d["title"] = "改版"
        dump(self.dest / "project.json", self.d)
        self.assertEqual(Project(self.dest, "old").data["title"], old_title)
        self.assertNotEqual(Project(self.dest).data["title"], old_title)

    def test_absolute_media(self):
        self.d["media"]["main"] = str(self.dest / "inputs" / "scene.mp4")
        dump(self.dest / "project.json", self.d)
        with self.assertRaisesRegex(ValueError, "relative"):
            Project(self.dest)

    def test_snapshot(self):
        (self.dest / "profile/style.json").write_text("{}")
        with self.assertRaises((ValueError, KeyError)):
            Project(self.dest)

    def test_captions_follow_source(self):
        self.d["voice"][0].update(start=8, stop=11.2)
        for c in self.d["cues"][:2]:
            c.update(start=c["start"] + 8, stop=c["stop"] + 8)
        self.assertEqual(self.p.compile().cues[0][:2], (0.12, 1.44))

    def test_transition_breaks_action(self):
        self.d["shots"][1]["dissolve"] = 0.4
        with self.assertRaisesRegex(ValueError, "Interrupted"):
            self.p.compile()

    def test_overlapping_captions(self):
        self.d["cues"][1]["start"] = 0.4
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.p.compile()

    def test_music_gate(self):
        del self.d["music"][0]["authorized"]
        with self.assertRaisesRegex(ValueError, "license"):
            self.p.compile()

    def test_chapter_gap(self):
        self.d["chapters"][2]["start"] += 0.5
        with self.assertRaisesRegex(ValueError, "Chapter"):
            self.p.compile()

    def test_layers(self):
        layers = Layers(self.p.compile())
        for item in layers.rects:
            if item["kind"] == "sub":
                a, _, b, _ = item["rect"]
                self.assertLessEqual(abs(a + b - 3840), 1)
        self.d["layers"][0]["point"] = [0.01, 0.01]
        with self.assertRaisesRegex(ValueError, "bound"):
            Layers(self.p)

    def test_tool_occlusion(self):
        self.d["protect"] = [{"span": [2, 3], "rect": [0.64, 0.55, 0.7, 0.68]}]
        with self.assertRaisesRegex(ValueError, "obstructs"):
            Layers(self.p.compile())

    def test_guide_shape(self):
        p = np.asarray(flower(40, 28, 5, "#AA6655", 0.43))[:, :, 3]
        self.assertTrue(90 < p.max() < 116 and p[0, 0] == 0 and len(set(p.flatten())) > 40)
        with self.assertRaisesRegex(ValueError, "Arrow too long"):
            marker(self.p.style, dict(kind="arrow", point=[0.2, 0.3], to=[0.5, 0.6]))

    def test_color(self):
        t = grade({})[0]
        self.assertTrue(np.array_equal(t[:, 0], np.arange(256)))
        self.assertTrue(np.array_equal(t[:, 0], t[:, 2]))
        self.d["shots"][0]["grade"]["gamma"] = 0.25
        with self.assertRaisesRegex(ValueError, "skin"):
            self.p.compile()

    def test_edge_and_limit(self):
        s = self.p.style["audio"]
        self.assertEqual(s["edge_limit"], -32)
        z = np.zeros((48000, 2), "f")
        z[-500:] = 0.7
        a, b = list(edges(z, self.d["voice"][0], s))
        self.assertFalse(a["alert"])
        self.assertTrue(b["alert"])
        self.assertLess(np.max(np.abs(limit(z * 3, -2.1))), 0.82)
        self.assertTrue(np.isfinite(eq(z, *s["eq"])).all())

    def test_stable_features(self):
        a = np.arange(18, dtype="f").reshape(3, 6)
        b = np.ones((6, 9), "f")
        self.assertTrue(np.array_equal(a.view(StableFilter) @ b, np.dot(a, b)))

    def test_registration(self):
        m, e = registration((1280, 720), [[0.31, 0.44], [0.63, 0.47]], 0.7)
        self.assertLess(e, 1e-6)
        self.assertAlmostEqual(np.linalg.norm(m[:, 0]), np.linalg.norm(m[:, 1]))
        with self.assertRaises(ValueError):
            registration((400, 300), [[0.6, 0.2], [0.3, 0.2]], 0.6)

    def test_alpha(self):
        rng = np.random.default_rng(3)
        z = rng.integers(0, 256, (143, 7, 4), dtype="uint8")
        for op in [0, 0.1, 0.333, 1]:
            a = rng.integers(0, 256, (150, 20, 3), dtype="uint8")
            b = a.copy()
            blend(a, z, 3, 1, op)
            blend(b, z, 3, 1, op, True)
            self.assertTrue(np.array_equal(a, b))
            with self.assertRaises(ValueError):
                blend(b, z, -1, 1)

    def test_unsafe_markup(self):
        self.assertNotIn("<", encode(['</script><img src="https://invalid">']))

    def test_invalid_zone(self):
        self.d["protect"] = [{"rect": [0.5, 0.2, 0.4, 0.6], "span": [0, 1]}]
        with self.assertRaisesRegex(ValueError, "protected"):
            self.p.compile()

    def test_privacy(self):
        self.assertTrue(inspect("assets/project.json", b"{}", [], "100644"))
        self.assertTrue(inspect("assets/bad.mp4", b"", "".split(), "100644"))
        self.assertTrue(inspect("engine/a.py", b"profile", ["profile"], "100644"))
        self.assertTrue(inspect("assets/d.json", b"x" * 300000, [], "100644"))
        self.assertTrue(inspect("assets/d.json", b"safe", [], "120000"))
