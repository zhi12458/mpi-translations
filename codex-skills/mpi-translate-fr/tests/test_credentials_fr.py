"""Synthetic fixtures only. Never read the user's credential store."""
import base64
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import credentials_fr as creds


class CredentialsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, DEEPSEEK_API_KEY=""))
        self.store = self.enterContext(patch.object(creds, "vault")).return_value
        self.store.get_password.return_value = None
        self.dialog = self.enterContext(patch.object(creds.subprocess, "run"))
        self.sample = "synthetic-test-only"

    def cli(self, *args):
        with patch.object(sys, "argv", ["credentials_fr.py", *args]), redirect_stdout(io.StringIO()) as out:
            creds.main()
            self.assertNotIn(self.sample, out.getvalue())
            return out.getvalue()

    def test_status_only_and_environment_override(self):
        self.assertIn("未配置", self.cli())
        self.store.reset_mock()
        os.environ["DEEPSEEK_API_KEY"] = self.sample
        self.assertIn("沿用", self.cli("--configure"))
        self.assertEqual(creds.lookup(), self.sample)
        self.store.get_password.assert_not_called()
        self.store.set_password.assert_not_called()
        self.dialog.assert_not_called()

    def test_existing_vault_entry(self):
        self.store.get_password.return_value = self.sample
        self.assertIn("沿用", self.cli("--configure"))
        self.assertEqual(creds.lookup(), self.sample)
        self.store.set_password.assert_not_called()
        self.dialog.assert_not_called()

    def test_local_masked_prompt_then_reuse(self):
        for platform in ("darwin", "win32"):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform), \
                    patch.dict(os.environ, SystemRoot="C:/Windows"):
                self.store.reset_mock()
                self.dialog.reset_mock()
                self.store.get_password.side_effect = [None, self.sample, self.sample]
                self.dialog.return_value = subprocess.CompletedProcess([], 0, self.sample.encode(), b"")
                self.assertIn("已保存", self.cli("--configure"))
                self.assertIn("沿用", self.cli("--configure"))
                self.dialog.assert_called_once()
                self.store.set_password.assert_called_once_with("mpi-fr-deepseek", creds.getpass.getuser(), self.sample)
                cmd = self.dialog.call_args.args[0]
                self.assertTrue(self.dialog.call_args.kwargs["capture_output"])
                script = cmd[-1] if platform == "darwin" else base64.b64decode(cmd[-1]).decode("utf-16-le")
                self.assertIn("hidden answer" if platform == "darwin" else "PasswordBox", script)
                self.assertNotIn(self.sample, script)

    def test_cancel_does_not_save(self):
        for status, error in ((1, b"cancelled (-128)"), (0, b"")):
            with patch.object(sys, "platform", "darwin"):
                self.dialog.return_value = subprocess.CompletedProcess([], status, b"", error)
                self.assertIn("未配置", self.cli("--configure"))
                self.store.set_password.assert_not_called()

    def test_error_never_prints_credentials_or_overwrites(self):
        with patch.object(creds, "ask", return_value="bad value"):
            with self.assertRaises(SystemExit):
                self.cli("--configure")
        self.store.get_password.side_effect = RuntimeError(self.sample)
        with self.assertRaises(SystemExit) as exc:
            self.cli("--configure")
        self.assertNotIn(self.sample, str(exc.exception))
        self.store.set_password.assert_not_called()
        self.dialog.assert_not_called()

    def test_failed_readback(self):
        with patch.object(creds, "ask", return_value=self.sample):
            with self.assertRaises(SystemExit) as exc:
                self.cli("--configure")
            self.assertNotIn(self.sample, str(exc.exception))
