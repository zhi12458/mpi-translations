"""Public assets and credential handling. Never touch real keyrings or APIs."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_install
import credentials_ja as credentials
import official
import scoring
from test_scoring import ROWS, review


class InstallChecks(unittest.TestCase):
    def test_assets_and_revision_identity(self):
        check_install.verify()
        public = [dict(r, manual_sha256=scoring.PUBLIC_MANUAL_SHA256) for r in ROWS]
        a = scoring.score(ROWS, review(ROWS))
        b = scoring.score(public, review(public))
        self.assertEqual(b["manual_sha256"], scoring.PUBLIC_MANUAL_SHA256)
        self.assertEqual(a["T"], b["T"])
        self.assertNotEqual(a["scope_sha256"], b["scope_sha256"])
        with self.assertRaises(ValueError):
            scoring.make_scope([ROWS[0], public[1]])

    @patch.object(credentials, "ask")
    @patch.object(credentials, "vault")
    def test_existing_and_missing_credentials(self, vault, ask):
        store = {}
        vault.return_value.get_password.side_effect = lambda name, user: store.get(name)
        vault.return_value.set_password.side_effect = lambda name, user, key: store.update({name: key})
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "synthetic", "SAKANA_API_KEY": ""}), \
             patch.object(Path, "is_file", return_value=False), patch.object(sys, "platform", "darwin"):
            self.assertIn("已配置", credentials.configure("deepseek", True))
            self.assertIn("未配置", credentials.configure("sakana"))
            ask.assert_not_called()
            with self.assertRaises(ValueError):
                official.secret("sakana")
            ask.side_effect = ["", "second-synthetic"]
            self.assertIn("未配置", credentials.configure("sakana", True))
            self.assertFalse(store)
            self.assertIn("已保存", credentials.configure("sakana", True))
            self.assertEqual(official.secret("sakana"), "second-synthetic")
            self.assertEqual(official.secret("deepseek"), "synthetic")
            self.assertNotIn("second-synthetic", credentials.configure("sakana", True))
            self.assertEqual(ask.call_count, 2)
