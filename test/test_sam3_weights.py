import hashlib
import sys
import tempfile
import unittest
from contextlib import ExitStack, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools import sam3_weights


class Sam3WeightInstallTests(unittest.TestCase):
    # Git blob IDs for b"hello\n" and the LFS pointer to b"abc".
    manifest = {
        "config.json": (6, "ce013625030ba8dba906f756967f9e9ca394464a"),
        "model.safetensors": (3, "80d7d501c2b256023dc42e46d958b9ac2ec283ee"),
    }

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.destination = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "sam3"
        self.download = Mock()
        stack.enter_context(patch.object(sam3_weights, "FILES", self.manifest))
        stack.enter_context(patch.object(sam3_weights, "CONTENT_SHA256", {
            self.manifest["config.json"][1]: hashlib.sha256(b"hello\n").hexdigest(),
            self.manifest["model.safetensors"][1]: hashlib.sha256(b"abc").hexdigest(),
        }))
        stack.enter_context(patch.dict(sys.modules, {
            "huggingface_hub": SimpleNamespace(hf_hub_download=self.download),
            "filelock": SimpleNamespace(FileLock=nullcontext),
        }))

    def test_interrupted_install_retries_corrupt_weight_and_reuses_valid_files(self):
        def fetch(repo, name, *, revision, local_dir, endpoint, force_download):
            self.assertEqual((repo, revision, endpoint),
                             ("facebook/sam3", sam3_weights.REVISION, "https://huggingface.co"))
            if name == "config.json":
                payload = b"hello\n"
            else:
                payload = b"abc" if force_download else b"bad"
            (local_dir / name).write_bytes(payload)

        self.download.side_effect = fetch
        with self.assertRaisesRegex(ValueError, "Integrity check"):
            sam3_weights.install(self.destination)
        self.assertFalse((self.destination / "model.safetensors").exists())
        sam3_weights.install(self.destination)
        self.assertEqual((self.destination / "model.safetensors").read_bytes(), b"abc")
        self.assertEqual(self.download.call_count, 3)
        self.download.reset_mock()
        sam3_weights.install(self.destination)
        self.download.assert_not_called()

    def test_different_existing_config_is_preserved(self):
        self.destination.mkdir()
        existing = self.destination / "config.json"
        existing.write_bytes(b"other\n")
        with self.assertRaisesRegex(ValueError, "Existing file differs"):
            sam3_weights.install(self.destination)
        self.assertEqual(existing.read_bytes(), b"other\n")
        self.download.assert_not_called()
