import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "updates"), str(HERE / "app")]
import mpi_update as flow
import mpi
import install
from test_updates import fixture, Ed25519PrivateKey


class EnglishUpdate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.base = self.home / ".mpi-codex/versions"
        self.dest = self.home / ".agents/skills/mpi-translate/SKILL.md"
        self.dest.parent.mkdir(parents=True)
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(flow, "PUBLIC", self.key.public_key().public_bytes_raw().hex()))
        self.fetch = self.enterContext(patch.object(flow, "fetch"))
        self.fetch.return_value = fixture(self.key, "en", 2, b"test")
        self.old = self.install(1)
        self.enterContext(patch.object(mpi, "HERE", self.old))
        self.enterContext(patch.object(mpi, "pin", return_value={}))
        self.project = self.home / "測試 稿"
        self.project.mkdir()
        self.doc = self.project / "test.txt"
        self.doc.write_text("公開測試。", encoding="utf8")

    def install(self, n):
        v = self.base / str(n)
        flow.python(v).parent.mkdir(parents=True)
        flow.python(v).touch()
        (v / "flow.json").write_text(json.dumps({"sequence": n}))
        (v / "id").write_text(v.name)
        flow.entry(v).write_text(f"entry {n}")
        self.dest.write_bytes(flow.entry(v).read_bytes())
        return v

    def test_shallow_toolkit_uses_locked_remote(self):
        path = self.home / "previous version" / "toolkit"
        with patch.object(install.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b"true\n"
            self.assertIsNone(install.reusable_toolkit(path))
            self.assertEqual(run.call_args.args[0][2], str(path))
            run.return_value.stdout = b"false\r\n"
            self.assertEqual(install.reusable_toolkit(path), path)
            run.return_value.returncode = 128
            self.assertIsNone(install.reusable_toolkit(path))

    def test_start_and_resume(self):
        initial = mpi.start(self.project, self.doc)
        self.assertEqual(initial["workflow"]["status"], "pending-consent")
        self.fetch.assert_called_once_with(flow.CHANNEL["en"], 16384)
        self.fetch.reset_mock()
        self.base.joinpath("../allow-update-smoke").touch()
        with patch.object(flow, "apply", side_effect=lambda *_: self.install(2)):
            fresh = flow.resolve("en", self.home / "new")
        self.assertEqual(fresh["status"], "updated")
        task = Path(initial["task"])
        self.assertEqual(flow.resolve("en", task, resume=True)["skill"], str(self.old))
        self.assertEqual(mpi.checked_task(self.project, task), task)
        with patch.object(mpi, "HERE", Path(fresh["skill"])):
            with self.assertRaises(ValueError):
                mpi.checked_task(self.project, task)
        self.assertEqual(self.fetch.call_count, 1)

    def test_verified_installer_and_failure(self):
        (self.base.parent / "allow-update-smoke").touch()
        self.fetch.side_effect = [self.fetch.return_value, b"test"]
        with patch.object(flow.subprocess, "run", side_effect=OSError()) as run:
            info = mpi.start(self.project, self.doc)
        self.assertEqual(run.call_args.args[0][-2:], ["mpi_setup.py", "--automatic"])
        self.assertEqual(info["workflow"]["status"], "fallback: OSError")
        self.assertEqual(self.dest.read_bytes(), flow.entry(self.old).read_bytes())
