"""Exercise setup with tiny local archives and no external commands."""

import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import setup_speech as setup


@unittest.skipUnless(sys.version_info >= (3, 13), "Path checks require Python 3.13")
class SetupTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "speech"
        hashes = {name: hashlib.sha256(name.encode()).hexdigest() for name in setup.MODELS}
        self.enterContext(patch.object(setup, "MODELS", hashes))
        self.run_cmd = self.enterContext(
            patch.object(setup.subprocess, "run", side_effect=self.fake_run)
        )
        self.fail_install = self.link = False

    def fake_run(self, args, **kwargs):
        if "--output" in args:
            path = Path(args[args.index("--output") + 1])
            with tarfile.open(path, "w:bz2") as archive:
                for name in setup.MODELS:
                    info = tarfile.TarInfo(f"{setup.RELEASE}/{name}")
                    if self.link:
                        info.type, info.linkname = tarfile.SYMTYPE, "other"
                    else:
                        info.size = len(name.encode())
                    archive.addfile(info, io.BytesIO(name.encode()))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.enterContext(patch.object(setup, "ARCHIVE_HASH", digest))
        elif "venv" in args:
            env = Path(args[-1])
            env.mkdir()
            (env / "pyvenv.cfg").touch()
        elif "install" in args:
            self.assertIn("--require-hashes", args)
            specs = args[args.index("-r") + 1].read_text().splitlines()
            self.assertEqual([line.split()[0] for line in specs], list(setup.PACKAGES))
            for line in specs:
                self.assertRegex(line, r" --hash=sha256:[a-f0-9]{64}$")
            if self.fail_install:
                raise subprocess.CalledProcessError(1, args)

    def test_archive_rejects_link(self):
        self.link = True
        with self.assertRaises(ValueError):
            setup.setup(self.root)
        self.assertFalse(self.root.exists())

    def test_incomplete_directory_is_untouched(self):
        self.root.mkdir()
        existing = self.root / "tokens.txt"
        existing.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            setup.setup(self.root)
        self.run_cmd.assert_not_called()
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_failed_install_cleans_up_then_retries_and_reuses(self):
        self.fail_install = True
        with self.assertRaises(subprocess.CalledProcessError):
            setup.setup(self.root)
        self.assertEqual(list(self.root.parent.iterdir()), [])
        self.fail_install = False
        setup.setup(self.root)
        setup.verify_models(self.root)
        self.run_cmd.reset_mock()
        setup.setup(self.root)
        self.run_cmd.assert_called_once()
        self.assertIn("-c", self.run_cmd.call_args.args[0])
        (self.root / "model.int8.onnx").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            setup.verify_models(self.root)
