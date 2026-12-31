"""Offline tests for all three teams. No user credential, network or real desktop."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
import mpi_keys as keys


class KeyTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, DEEPSEEK_API_KEY="", SAKANA_API_KEY=""))
        self.store = self.enterContext(patch.object(keys, "vault")).return_value
        self.store.get_password.return_value = "old-private-sample"
        self.ask = self.enterContext(patch.object(keys, "ask", return_value="new-private-sample"))
        self.host = self.enterContext(patch.object(keys.http.client, "HTTPSConnection"))
        self.conn = self.host.return_value
        self.reply = self.conn.getresponse.return_value
        self.reply.status = 200
        self.reply.read.return_value = b'{"is_available": true}'

    def command(self, *args, code=0):
        with patch.object(sys, "argv", ["mpi_keys.py", *args]), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(keys.main(), code)
            self.assertNotIn("private-sample", out.getvalue())
            return out.getvalue()

    def test_consent_and_status(self):
        self.command("en", "deepseek", "--check", code=1)
        self.command("fr", "deepseek", "--replace", code=1)
        self.command("fr", "sakana", "--replace", "--confirm-online", code=1)
        self.store.get_password.assert_not_called()
        self.assertIn("未联网", self.command("ja", "deepseek", "--status"))
        self.store.get_password.return_value = None
        self.command("en", "deepseek", "--check", "--confirm-online", code=1)
        self.command("fr", "deepseek", "--status", code=1)
        self.ask.assert_not_called()
        self.host.assert_not_called()

    def test_check_exact_target_and_no_write(self):
        for group, provider, host, path in [
            ("fr", "deepseek", "api.deepseek.com", "/user/balance"),
            ("ja", "sakana", "api.sakana.ai", "/v1/models"),
        ]:
            self.host.reset_mock()
            if provider == "sakana":
                self.reply.read.return_value = b'{"data":[{"id":"sakana-namazu"}]}'
            self.command(group, provider, "--check", "--confirm-online")
            self.host.assert_called_once_with(host, timeout=15)
            self.conn.request.assert_called_once_with("GET", path, headers={
                "Authorization": "Bearer old-private-sample", "Accept": "application/json"})
            self.conn.close.assert_called_once()
        self.store.set_password.assert_not_called()
        self.ask.assert_not_called()

    def test_replace_after_success_only(self):
        for group, service, user in [("en", "mpi-strategy-t1-deepseek", "default"),
                                     ("fr", "mpi-fr-deepseek", keys.getpass.getuser()),
                                     ("ja", "mpi-ja-deepseek", keys.getpass.getuser())]:
            self.store.reset_mock()
            self.store.get_password.side_effect = ["old", "old", self.ask.return_value]
            self.command(group, "deepseek", "--replace", "--confirm-online")
            self.ask.assert_called_with(group, "deepseek")
            self.store.set_password.assert_called_once_with(service, user, "new-private-sample")
        self.assertEqual(keys.identity("ja", "sakana"), ("mpi-ja-sakana", keys.getpass.getuser()))

    def test_legacy_and_environment(self):
        with patch.dict(os.environ, SAKANA_API_KEY="env-private-sample"):
            self.command("ja", "sakana", "--replace", "--confirm-online", code=1)
            self.command("ja", "sakana", "--status")
            self.store.get_password.assert_not_called()
            self.ask.assert_not_called()
        with patch.object(sys, "platform", "darwin"):
            self.store.get_password.side_effect = [None, "old-private-sample", None, self.ask.return_value]
            self.command("ja", "deepseek", "--replace", "--confirm-online")
            self.store.set_password.assert_called_once_with("mpi-ja-deepseek", keys.getpass.getuser(), self.ask.return_value)
        with patch.object(Path, "is_file", return_value=True), patch.object(Path, "read_text", return_value="legacy"):
            self.store.get_password.side_effect = [None]
            self.assertEqual(keys.current("ja", "sakana", self.store, ("test", "test")), ("legacy", "legacy"))

    def test_cancel_or_bad_format(self):
        for key in ["", "has space", "a\nb", "测试"]:
            self.ask.return_value = key
            self.command("en", "deepseek", "--replace", "--confirm-online", code=1)
        self.host.assert_not_called()
        self.store.set_password.assert_not_called()

    def test_auth_failure_unavailable_redirect_and_malformed_body(self):
        for status, data in [(301, {}), (401, {}), (403, {}), (429, {}), (502, {}),
                             (200, {"is_available":False}), (200, {"is_available":"true"}), (200, [])]:
            self.reply.status = status
            self.reply.read.return_value = json.dumps(data).encode()
            self.command("fr", "deepseek", "--replace", "--confirm-online", code=1)
        self.reply.read.return_value = b'{"data":[{"id":"other"}]}'
        self.command("ja", "sakana", "--replace", "--confirm-online", code=1)
        self.reply.read.return_value = b"private-sample bad data"
        self.command("en", "deepseek", "--replace", "--confirm-online", code=1)
        self.conn.request.side_effect = TimeoutError("private-sample")
        self.command("fr", "deepseek", "--replace", "--confirm-online", code=1)
        self.store.set_password.assert_not_called()
        self.store.delete_password.assert_not_called()

    def test_save_failure_restores_original_and_network_race(self):
        self.store.get_password.side_effect = ["old", "different"]
        self.command("ja", "deepseek", "--replace", "--confirm-online", code=1)
        self.store.set_password.assert_not_called()
        self.store.get_password.side_effect = ["old", "old", OSError(), self.ask.return_value, "old"]
        self.command("fr", "deepseek", "--replace", "--confirm-online", code=1)
        self.assertEqual(self.store.set_password.call_args.args[-1], "old")
        self.store.get_password.side_effect = [None, None, OSError(), self.ask.return_value, None]
        self.command("en", "deepseek", "--replace", "--confirm-online", code=1)
        self.store.delete_password.assert_called_once_with("mpi-strategy-t1-deepseek", "default")

    def test_no_error_details(self):
        self.store.get_password.side_effect = OSError("private-sample")
        self.command("ja", "deepseek", "--check", "--confirm-online", code=1)
        with redirect_stderr(io.StringIO()) as out, self.assertRaises(SystemExit):
            self.command("en", "deepseek", "--replace", "private-sample")
        self.assertNotIn("private-sample", out.getvalue())
