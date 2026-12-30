import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

SK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SK / "scripts"))
import scoring
from check_install import assets


class PublicResources(unittest.TestCase):
    def test_public_materials(self):
        self.assertEqual(assets(SK / "assets")["multiple_french_forms"], 164)
        with TemporaryDirectory() as temp:
            (Path(temp) / "法语翻译流程标准202612-V2.pdf").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "摘要"):
                assets(Path(temp))

    def test_prior_scope_requires_exact_match(self):
        rows = [{"id": "P001", "zh": "稍等。", "fr": "Un instant."}]
        with patch.object(scoring, "MANUAL_SHA256", scoring.ORIGINAL_MANUAL_SHA256):
            old = scoring.make_scope(rows)
        new = scoring.make_scope(rows)
        self.assertNotEqual(old["scope_sha256"], new["scope_sha256"])
        self.assertEqual(scoring.make_scope(rows, prior_scope=old["scope_sha256"]), old)
        self.assertEqual(scoring.make_scope(rows, prior_scope="wrong"), new)
        report = scoring.score(dict(rows=rows, coverage=["P001"], issues=[], accuracy_assessable=True,
                                    materials_complete=True, target_sha256=old["target_sha256"],
                                    scope_sha256=old["scope_sha256"]))
        self.assertEqual(report["manual_sha256"], scoring.ORIGINAL_MANUAL_SHA256)
