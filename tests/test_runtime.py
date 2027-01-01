"""Behavior checks for unattended installs, public Git and verified asset mirrors."""

import hashlib
import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine.paths import HOME, ROOT
from scripts import client
from scripts import environment as setup


CORE = os.environ.get("BEAUTY_CORE_ONLY") == "1"


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name).resolve()
        self.clean = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(self.folder),
            "BEAUTY_HOME": str(self.folder / "runtime"),
        }
        self.clean["BEAUTY_FONTS_ENDPOINT"] = "https://fonts.example.test/archive/google/fonts/"
        self.clean["HF_ENDPOINT"] = "https://hf.example.test/hub/"
        env = patch.dict(os.environ, self.clean, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_nonstandard_host_paths_survive_clean_shell(self):
        # These commands deliberately live outside every fallback path.
        tools = self.folder / "unusual prefix" / "bin"
        tools.mkdir(parents=True)
        for name in ("node", "npm", "ffmpeg", "ffprobe", "my-browser"):
            p = tools / name
            p.write_text("#!/bin/sh\necho " + name + "-local\n")
            p.chmod(0o700)
        runtime = Path(self.clean["BEAUTY_HOME"])
        with (
            patch.object(setup, "HOME", runtime),
            patch.dict(os.environ, PATH=str(tools), BEAUTY_CHROME=str(tools / "my-browser")),
        ):
            setup.pin_tools()
            setup.pin_tools()
        shell = """ . "$(dirname "$0")/env.sh"
        node; npm; ffmpeg; ffprobe; "$BEAUTY_CHROME"
        """
        env = {k: v for k, v in self.clean.items() if k in ("HOME", "PATH", "BEAUTY_HOME")}
        got = subprocess.check_output(
            ["/bin/sh", "-ec", shell, str(ROOT / "scripts/setup.sh")], env=env, text=True
        )
        self.assertEqual(
            got.splitlines(),
            [f"{n}-local" for n in ("node", "npm", "ffmpeg", "ffprobe", "my-browser")],
        )
        self.assertNotIn(str(tools), env["PATH"])

    def test_installed_commands_in_minimal_path(self):
        cmd = """ . "$(dirname "$0")/env.sh"
        if [ "${BEAUTY_CORE_ONLY:-0}" != 1 ]; then node -v; fi
        ffmpeg -version
        ffprobe -version
        """
        result = subprocess.check_output(
            ["/bin/sh", "-ec", cmd, str(ROOT / "scripts/beauty")],
            env={
                "HOME": str(self.folder),
                "PATH": "/usr/bin:/bin",
                "BEAUTY_HOME": str(HOME),
                "BEAUTY_CORE_ONLY": "1" if CORE else "0",
            },
            text=True,
        )
        self.assertIn("ffmpeg version", result)
        self.assertIn("ffprobe version", result)
        if not CORE:
            self.assertGreaterEqual(int(result.splitlines()[0].split(".")[0].lstrip("v")), 20)

    def test_pinning_protects_existing_file(self):
        path = self.folder / "toolchain" / "ffmpeg"
        path.parent.mkdir()
        path.write_text("leave me")
        with (
            patch.object(setup, "HOME", self.folder),
            patch.object(setup.shutil, "which", return_value=sys.executable),
        ):
            with self.assertRaisesRegex(ValueError, "Refusing"):
                setup.pin_tools()
        self.assertEqual(path.read_text(), "leave me")

    def test_anonymous_public_updates(self):
        with (
            patch.dict(
                os.environ, GH_TOKEN="example", GITHUB_TOKEN="example", GIT_ASKPASS="example"
            ),
            patch.object(client.sp, "run") as invoke,
        ):
            invoke.return_value.stdout = "a" * 40 + "\trefs/tags/v1.1.1"
            self.assertEqual(client.latest(), ("1.1.1", "a" * 40))
            argv = invoke.call_args.args[0]
            environ = invoke.call_args.kwargs["env"]
            self.assertEqual(environ["GIT_TERMINAL_PROMPT"], "0")
            self.assertNotIn("GH_TOKEN", environ)
            self.assertNotIn("GITHUB_TOKEN", environ)
            self.assertNotIn("GIT_ASKPASS", environ)
            self.assertIn("credential.helper=", argv)
            self.assertIn("protocol.https.allow=always", argv)
            self.assertIn("https://github.com/delu543/beauty-tutorial-autoedit.git", argv)
            self.assertEqual(client.runtime_env()["HF_ENDPOINT"], self.clean["HF_ENDPOINT"])

    def test_mirror_paths_and_cached_checks(self):
        calls = []

        def transfer(url, path):
            calls.append(url)
            # Use the already verified bytes without any network dependency.
            kind = "fonts" if path.suffix == ".ttf" else "asr"
            path.symlink_to(HOME / kind / path.name)

        with (
            patch.object(setup, "HOME", self.folder),
            patch.object(setup, "download", side_effect=transfer),
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(ValueError):
                setup.assets()
            self.assertFalse(calls)
            setup.assets(True)
            self.assertEqual(len(calls), 4 + len(setup.asr["sha256"]))
            self.assertTrue(
                all(
                    x.startswith(
                        self.clean["BEAUTY_FONTS_ENDPOINT"] + setup.fonts["revision"] + "/ofl/"
                    )
                    for x in calls[:4]
                )
            )
            self.assertTrue(all("%5B" in x and "%5D" in x for x in calls[:4]))
            prefix = (
                self.clean["HF_ENDPOINT"]
                + setup.asr["repo"]
                + "/resolve/"
                + setup.asr["revision"]
                + "/"
            )
            self.assertTrue(all(x.startswith(prefix) for x in calls[4:]))
            with patch.dict(os.environ, HF_ENDPOINT="invalid", BEAUTY_FONTS_ENDPOINT="invalid"):
                setup.assets()
                setup.assets(True)
            self.assertEqual(len(calls), 4 + len(setup.asr["sha256"]))

    def test_download_failures_leave_original_untouched(self):
        good = hashlib.sha256(b"required contents").hexdigest()
        for name in ("HF_ENDPOINT", "BEAUTY_FONTS_ENDPOINT"):
            target = self.folder / name
            target.write_bytes(b"old cache")
            for fail in (True, False):

                def broken(url, path):
                    path.write_bytes(b"truncated")
                    if fail:
                        raise OSError("network unavailable")

                with (
                    patch.object(setup, "download", side_effect=broken),
                    redirect_stdout(io.StringIO()),
                ):
                    with self.assertRaisesRegex(
                        RuntimeError if fail else ValueError,
                        "Download failed" if fail else "SHA-256 mismatch",
                    ):
                        setup.fetch_asset(
                            target, good, name, "https://official.example.test", "f", True
                        )
                self.assertEqual(target.read_bytes(), b"old cache")
                self.assertFalse(list(self.folder.glob(".fetch-*")))

    def test_endpoint_validation(self):
        for endpoint in (
            "http://host.test",
            "file:///tmp/asset",
            "https://owner@server.test",
            "https://example.test?key=x",
            "https://example.test#bad",
            "https://test:invalid",
        ):
            with patch.dict(os.environ, HF_ENDPOINT=endpoint), self.assertRaises(ValueError):
                setup.mirror_base("HF_ENDPOINT", "https://example.test")
        with patch.dict(os.environ, HF_ENDPOINT=""):
            self.assertEqual(
                setup.mirror_base("HF_ENDPOINT", "https://huggingface.co"),
                "https://huggingface.co",
            )
        with self.assertRaises(ValueError):
            setup.HTTPSRedirect().redirect_request(
                None, None, 302, "", None, "http://elsewhere.test"
            )
