"""Exercise the explicit installer with tiny archives, no network or model cache."""

import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import setup_acoustic as setup


class AcousticInstallation(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = folder / "weights"
        self.archive = folder / "local.tar.bz2"
        hashes = {name: hashlib.sha256(name.encode()).hexdigest() for name in setup.FILES}
        self.enterContext(patch.object(setup, "FILES", hashes))
        self.curl = self.enterContext(patch.object(setup.subprocess, "run"))

    def bundle(self, link=False):
        with tarfile.open(self.archive, "w:bz2") as archive:
            for name in (*setup.FILES, "test_wavs/sample.wav", "../ignored"):
                info = tarfile.TarInfo(f"{setup.RELEASE}/{name}")
                if link and name == "tokens.txt":
                    info.type, info.linkname = tarfile.SYMTYPE, "other"
                else:
                    info.size = len(name)
                archive.addfile(info, io.BytesIO(name.encode()))
        self.enterContext(patch.object(setup, "DIGEST", hashlib.sha256(self.archive.read_bytes()).hexdigest()))

    def test_offline_install_verifies_and_reuses_only_models(self):
        self.bundle()
        setup.install(self.root, self.archive)
        self.assertEqual({p.name for p in self.root.iterdir()}, set(setup.FILES))
        self.assertTrue(self.archive.is_file())
        setup.install(self.root)
        token = self.root / "tokens.txt"
        token.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            setup.install(self.root)
        self.assertEqual(token.read_bytes(), b"keep")
        self.curl.assert_not_called()

    def test_bad_archive_bad_member_or_link_never_publishes(self):
        self.bundle(link=True)
        with self.assertRaises(ValueError):
            setup.install(self.root, self.archive)
        self.bundle()
        with patch.dict(setup.FILES, {"tokens.txt": "0" * 64}), self.assertRaisesRegex(ValueError, "SHA-256"):
            setup.install(self.root, self.archive)
        self.archive.write_bytes(b"not a model")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            setup.install(self.root, self.archive)
        self.assertEqual(list(self.root.parent.iterdir()), [self.archive])
        self.curl.assert_not_called()

    def test_download_also_pins_archive_and_rejects_model_links(self):
        self.bundle()

        def download(args, check):
            self.assertTrue(check)
            self.assertEqual(args[-1], setup.URL)
            Path(args[args.index("--output") + 1]).write_bytes(self.archive.read_bytes())

        self.curl.side_effect = download
        with patch.object(setup, "DIGEST", "0" * 64), self.assertRaisesRegex(ValueError, "SHA-256"):
            setup.install(self.root)
        setup.install(self.root)
        token = self.root / "tokens.txt"
        saved = token.rename(self.root.parent / "tokens.txt")
        token.symlink_to(saved)
        with self.assertRaises(ValueError):
            setup.verify(self.root)
