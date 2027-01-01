"""First-use regressions, including intentionally wrong editorial decisions."""

import io
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pillow_heif
from PIL import Image

from engine import director, editorial, ingest, intake, space, tracking
from engine.paths import ROOT, read
from scripts import client


class FirstUse(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name).resolve()
        self.dest = self.base / "p"
        self.rows = [
            dict(start=0.3, stop=2.0, text="如果脸长，就不要照着我的方向扫腮红。"),
            dict(start=2.2, stop=4.0, text="松手后睁开眼睛检查。"),
        ]

    def test_public_without_git(self):
        def packet(text):
            return f"{len(text) + 4:04x}".encode() + text

        oid = b"b" * 40
        data = (
            packet(b"# service=git-upload-pack\n")
            + b"0000"
            + packet(b"a" * 40 + b" refs/tags/v1.3.0\n")
            + packet(oid + b" refs/tags/v1.3.0^{}\n")
            + b"0000"
        )
        self.assertEqual(client.public_refs(data), ("1.3.0", oid.decode()))
        with self.assertRaises(ValueError):
            client.public_refs(data[:-3])

    def archive(self, path, comment=b"a" * 40):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.comment = comment
            z.writestr(client.NAME + "-" + "a" * 40 + "/" + path, "abc")
        return buf.getvalue()

    def test_archive_recognition(self):
        names = client.unpack(self.archive("scripts/a.py"), self.dest, "a" * 40)
        self.assertEqual(names, ["scripts/a.py"])
        self.assertEqual((self.dest / names[0]).read_text(), "abc")

    def test_archive_wrong_reference(self):
        with self.assertRaisesRegex(ValueError, "commit mismatch"):
            client.unpack(self.archive("a", b"b" * 40), self.dest, "a" * 40)

    def test_archive_scope(self):
        with self.assertRaisesRegex(ValueError, "Invalid release path"):
            client.unpack(self.archive("../bad"), self.dest, "a" * 40)
        self.assertFalse((self.base / "bad").exists())

    def test_repair_stale_runtime(self):
        with (
            patch.dict(client.os.environ, {"BEAUTY_CORE_ONLY": "0"}),
            patch.object(
                client.sp,
                "run",
                side_effect=[
                    subprocess.CalledProcessError(1, "check"),
                    None,
                    None,
                    None,
                ],
            ) as run,
        ):
            client.validate(ROOT, False)
            self.assertEqual(run.call_count, 4)
            self.assertEqual(len(run.call_args_list[1].args[0]), 1)
            self.assertEqual(run.call_args.args[0][-1], "test")

    def test_mixed_parent_changes_nothing(self):
        for i, name in enumerate(["原素材与成片", "素材 & 成片", "原素材", "shoot"]):
            d = self.base / name
            (d / "原素材").mkdir(parents=True)
            (d / "原素材/a.MOV").write_bytes(b"portrait")
            (d / "参考成片.mp4").write_bytes(b"landscape")

            def probe(path):
                portrait = path.read_bytes() == b"portrait"
                v = dict(
                    codec_type="video",
                    width=1080 if portrait else 1920,
                    height=1920 if portrait else 1080,
                    avg_frame_rate="30/1",
                )
                return dict(streams=[v], format=dict(duration=3 if portrait else 8))

            dest = self.base / str(i)
            with patch.object(intake, "probe", side_effect=probe):
                intake.ingest(dest, [d])
            config = read(dest / "project.json")
            self.assertEqual((config["aspect"], config["fps"]), ("9:16", 30))
            self.assertFalse(read(dest / "notes/intake.json")["confirm_camera"])

    def test_heic_still(self):
        image = self.base / "封面.HEIC"
        source = Image.new("RGB", (384, 288), (138, 94, 74))
        if sys.platform == "darwin":
            source.save(self.base / "probe.png")
            subprocess.run(
                [
                    "/usr/bin/sips",
                    "-s",
                    "format",
                    "heic",
                    self.base / "probe.png",
                    "--out",
                    image,
                ],
                check=True,
                capture_output=True,
            )
        else:
            pillow_heif.from_pillow(source).save(image, quality=96)
        before = image.read_bytes()
        intake.ingest(self.dest, [image])
        item = read(self.dest / "notes/intake.json")["files"][0]
        self.assertEqual(item["role_hint"], "封面候选")
        self.assertIn("conversion", item)
        self.assertEqual(before, image.read_bytes())
        new = (
            self.dest / "inputs" / read(self.dest / "project.json")["media"][item["id"]]
        )
        with Image.open(new) as f:
            self.assertEqual(f.size, (384, 288))
            self.assertLess(
                max(abs(a - b) for a, b in zip(f.getpixel((0, 0)), (138, 94, 74))), 6
            )

    def test_disk_refusal_before_import(self):
        path = self.base / "test.txt"
        path.write_text("demo")
        with patch.object(
            space.shutil, "disk_usage", return_value=SimpleNamespace(free=1)
        ):
            with self.assertRaisesRegex(ValueError, "MiB"):
                intake.ingest(self.dest, [path])
        self.assertFalse(self.dest.exists())

    def test_analysis_idempotent_and_recoverable(self):
        (self.dest / "inputs").mkdir(parents=True)
        f = self.dest / "inputs/a.mov"
        f.write_bytes(b"sample")

        def write(d, src, work, *_):
            (work / "metadata.json").write_text("{}")

        with patch.object(ingest, "_analyze", side_effect=write) as fn:
            target = ingest.inspect(self.dest, f.name)
            self.assertEqual(target, ingest.inspect(self.dest, f.name))
            self.assertEqual(fn.call_count, 1)
            (target / "metadata.json").write_text("my old edits")
            ingest.inspect(self.dest, f.name)
            self.assertEqual(fn.call_count, 2)
            saved = next((self.dest / "notes/history").glob("*/metadata.json"))
            self.assertEqual(saved.read_text(), "my old edits")
            f.write_bytes(b"new source")
            fn.side_effect = ValueError("incomplete")
            with self.assertRaisesRegex(ValueError, "incomplete"):
                ingest.inspect(self.dest, f.name)
            self.assertEqual(read(target / "metadata.json"), {})

    def test_do_not_rewrite_terms(self):
        rows = [dict(start=1, stop=2, text="这支唇釉", uncertain=[])]
        result = ingest.attention(rows, director.WORDS)
        self.assertEqual(result[0]["text"], rows[0]["text"])
        self.assertIn("唇油", result[0]["terms"][0]["compare"])

    def test_same_camera_draft(self):
        d = director.scaffold({"fps": 30}, "x", "x", 4.8, self.rows, "auto", "妆教")
        self.assertTrue(d["rough_cut"])
        self.assertTrue(d["actions"] and d["steps"])
        self.assertEqual(d["voice"][0]["src"], "x")
        self.assertTrue(
            all(a["stop"] <= b["start"] for a, b in zip(d["cues"], d["cues"][1:]))
        )
        self.assertTrue("不要" in "".join(r["text"] for r in d["cues"]))

    def test_no_invented_dialogue(self):
        with self.assertRaises(ValueError):
            director.scaffold({"fps": 25}, "a", "a", 10, [], "talk", "")
        for kind in ("talk", "course", "tutorial"):
            d = director.scaffold({"fps": 25}, "a", "a", 4, self.rows, kind, "")
            self.assertEqual(
                "".join(r["text"] for r in d["cues"]),
                "".join(r["text"] for r in self.rows),
            )

    def test_preserve_teaching_signals(self):
        tagged = director.suggest(self.rows)
        self.assertIn("适用", tagged[0]["signals"])
        self.assertIn("自测", tagged[1]["signals"])
        self.assertTrue(all(r["protect"] for r in tagged))

    def test_semantics(self):
        for text, heard in [
            ("用2号", "用3号"),
            ("适合干皮", "不适合干皮"),
            ("喜欢唇油", "喜欢唇釉"),
            ("与原声无关", ""),
            ("抬头看看", "换个方法"),
        ]:
            self.assertTrue(editorial.cue_issues(text, heard))
        self.assertFalse(editorial.cue_issues("画完看这里", "画完，看这里。"))

    def test_editorial_signoff(self):
        form = dict(
            decisions={"Q1": "检查过两种方向和手势"},
            role="agent",
            notes="手势保留完整，图示落在正面取景",
        )
        report = dict(rough=True, items=[dict(id="Q1")])
        with self.assertRaises(ValueError):
            editorial.acceptance(form, report)
        report["rough"] = False
        with self.assertRaises(ValueError):
            editorial.acceptance(dict(form, decisions={}), report)
        # A bare legacy comment must not sign off a new candidate. Old runs use their pinned engine.
        with self.assertRaises(ValueError):
            editorial.acceptance(form, report)

    def test_track_motion_and_loss(self):
        rng = np.random.default_rng(123)
        base = rng.integers(0, 245, (300, 500), dtype="uint8")
        seq = [np.roll(base, 2 * i, axis=1) for i in range(9)]
        seq += [np.zeros_like(base), base]
        path = list(tracking.follow(iter(seq), [0.5, 0.5]))
        for i, item in enumerate(path[:9]):
            self.assertIsNotNone(item)
            self.assertAlmostEqual(item[0] * 500, 2 * i, delta=0.6)
        self.assertEqual(path[9:], [None, None])

    def test_track_flat_surface(self):
        self.assertEqual(
            list(tracking.follow([np.zeros((250, 250), "uint8")] * 3, [0.5, 0.5])),
            [None] * 3,
        )
