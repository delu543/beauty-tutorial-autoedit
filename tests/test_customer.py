"""Exercise client behaviors in disposable homes with no network or personal media."""

import io
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine.intake import ingest
from engine.paths import ROOT, dump, read, sha
from engine.project import Project
from scripts import client
from scripts.new_project import create


class Customer(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / "demo"
        self.source = self.home / "混合 input"
        self.source.mkdir()
        self.store = self.home / "managed" / "versions"
        self.link = self.home / "skills" / client.NAME
        p = patch.multiple(client, STORE=self.store, ENTRY=self.link)
        p.start()
        self.addCleanup(p.stop)

    def test_same_names_duplicates_and_notes(self):
        for name in ("拍摄", "参考", "另一个"):
            (self.source / name).mkdir()
            (self.source / name / "A.MOV").write_bytes(
                ("one" if name == "参考" else "two").encode()
            )
        (self.source / "笔记.md").write_text("资料")
        (self.source / "运行.sh").write_text("exit 1")
        (self.source / "别的.txt").symlink_to(self.source / "笔记.md")
        with patch("engine.intake.probe", return_value={"streams": [{"codec_type": "video"}]}):
            ingest(self.project, [self.source])
        r = read(self.project / "notes/intake.json")
        self.assertEqual(len(r["duplicates"]), 1)
        self.assertEqual(len(r["skipped"]), 2)
        self.assertEqual(len(r["files"]), 3)
        self.assertEqual(len(read(self.project / "project.json")["media"]), 2)
        self.assertIn("参考候选", [x["role_hint"] for x in r["files"]])
        n = next(x for x in r["files"] if x["kind"] == "note")
        (self.project / "inputs" / n["file"]).write_text("changed")
        self.assertEqual((self.source / "笔记.md").read_text(), "资料")
        with self.assertRaises(ValueError):
            ingest(self.project, [self.source])

    def test_invalid_or_unscoped_import(self):
        for source in [self.source, Path.home(), ROOT]:
            with self.assertRaises(ValueError):
                ingest(self.project, [source])
        self.assertFalse(self.project.exists())

    def test_asset_does_not_install_or_authorize_music(self):
        bad = self.source / "bgm.wav"
        bad.write_bytes(b"not audio")
        with patch("engine.intake.probe", side_effect=ValueError()):
            ingest(self.project, [bad])
        d = read(self.project / "project.json")
        self.assertEqual(d["music"], [])
        self.assertEqual(d["media"], {})
        self.assertIn("warning", read(self.project / "notes/intake.json")["files"][0])

    def test_version_sorting_and_pin(self):
        refs = [
            ("1.1.0", "a"),
            ("1.1.12", "b"),
            ("1.1.12^{}", "c"),
            ("1.1.9", "d"),
            ("1.2.0-beta", "e"),
            ("2.0.0", "f"),
        ]
        output = "\n".join(letter * 40 + "\trefs/tags/v" + v for v, letter in refs)
        self.assertEqual(client.parse_tags(output), ("1.1.12", "c" * 40))
        with self.assertRaises(ValueError):
            client.parse_tags("")

    def test_installer_preserves_nonmanaged(self):
        self.link.mkdir(parents=True)
        with patch.object(client, "latest") as query:
            with self.assertRaises(ValueError):
                client.sync()
            query.assert_not_called()
        self.assertTrue(self.link.is_dir())

    def fake_release(self, v, oid):
        root = self.store / ("v" + v) / client.NAME
        root.mkdir(parents=True)
        names = [
            "package.json",
            "SKILL.md",
            "scripts/beauty",
            "scripts/setup.sh",
            "scripts/client.py",
            "references/regression-guard.md",
        ]
        for name in names:
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((ROOT / name).read_bytes())
        dump(root / "release.json", dict(version=v, files={k: sha(root / k) for k in names}))
        dump(
            root.parent / "installed.json",
            dict(version=v, commit=oid, inventory=sha(root / "release.json")),
        )
        return root

    def test_update_failure_rollback_and_resume(self):
        with (
            patch.object(client, "latest", return_value=("1.1.0", "a" * 40)),
            patch.object(client, "stage", side_effect=self.fake_release),
        ):
            original = client.sync()
            self.assertEqual(original, client.sync())
        self.project.mkdir()
        dump(
            self.project / "engine-lock.json",
            {"version": "1.1.0", "manifest": sha(original / "release.json")},
        )
        with (
            redirect_stderr(io.StringIO()),
            patch.object(client, "HERE", original),
            patch.object(client, "latest", side_effect=OSError()) as latest,
        ):
            self.assertEqual(client.for_new(True), original)
            latest.assert_not_called()
            self.assertEqual(client.for_new(), original)
        with (
            patch.object(client, "latest", return_value=("1.1.1", "b" * 40)),
            patch.object(client, "HERE", original),
        ):
            with (
                redirect_stderr(io.StringIO()),
                patch.object(client, "stage", side_effect=ValueError("bad install")),
            ):
                self.assertEqual(client.for_new(), original)
                self.assertEqual(self.link.resolve(), original)
            with patch.object(client, "stage", side_effect=self.fake_release):
                updated = client.for_new()
        self.assertNotEqual(updated, original)
        self.assertEqual(client.current(), updated)
        with patch.object(client, "HERE", updated):
            self.assertEqual(client.resume(self.project), original)
        with patch.object(client, "latest", return_value=("1.1.0", "a" * 40)):
            self.assertEqual(client.sync(), updated)
        with patch.object(client, "latest", return_value=("1.1.1", "c" * 40)):
            with self.assertRaises(ValueError):
                client.sync()
        self.assertEqual(client.current(), updated)

    def test_wrong_runtime_blocked(self):
        create(self.project)
        self.assertEqual(client.resume(self.project), ROOT)
        dump(self.project / "engine-lock.json", dict(version="1.1.0", manifest="0" * 64))
        with self.assertRaises(ValueError):
            Project(self.project)
        with self.assertRaises(ValueError):
            client.resume(self.project)
