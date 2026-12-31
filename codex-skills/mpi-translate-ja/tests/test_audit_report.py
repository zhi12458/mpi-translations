"""An off-by-ID review must remain attributable to its actual quoted paragraph."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_report import codex_receipts, issue_location


class TestReviewCitations(unittest.TestCase):
    def test_only_an_explicit_stop_with_no_reader_artifacts_is_untested(self):
        from audit_report import blocked_before_reading

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            blocked = dict(eligible=False, blockers=["重要待确认"])
            self.assertTrue(blocked_before_reading(root, blocked))
            self.assertFalse(blocked_before_reading(root, {}))
            self.assertFalse(blocked_before_reading(root, dict(eligible=False, blockers=[])))
            self.assertFalse(blocked_before_reading(root, dict(eligible=True, blockers=[])))
            (root / "gpt-dharma").mkdir()
            self.assertFalse(blocked_before_reading(root, blocked))
            self.assertIn("佛法学习者盲读", codex_receipts(root, [root], [], reading_blocked=True))

    def test_unused_service_and_missing_receipt_are_distinct(self):
        from audit_report import receipts

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "authorization.json").write_text('{"limits":{"deepseek":11,"sakana":3}}')
            gaps = []
            receipts(root, gaps, reading_blocked=True)
            self.assertTrue(any("DeepSeek" in item for item in gaps))
            self.assertFalse(any("Sakana" in item for item in gaps))
            for blocked in (False, True):
                if blocked:
                    (root / "calls/sakana-001-general").mkdir(parents=True)
                gaps = []
                receipts(root, gaps, reading_blocked=blocked)
                self.assertTrue(any("Sakana" in item for item in gaps))

    def test_import_does_not_conceal_failed_editor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gpt-polish").mkdir()
            (root / "gpt-polish/receipt.json").write_text('{"status":"failed"}')
            (root / "polish.json").write_text(
                '{"source":"imported","declared_session":"independent-123","result":{}}')
            gaps = []
            page = codex_receipts(root, [root], gaps)
            self.assertIn("independent-123", page)
            self.assertIn("调用失败，未采用", page)
            self.assertTrue(any("导入" in s for s in gaps))

    def test_summary_files_are_not_separate_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "control-check.json").write_text("{}")
            (root / "pilot-summary.json").write_text("{}")
            (root / "control-first").mkdir()
            page = codex_receipts(root, [root], [])
            self.assertIn("control-first", page)
            self.assertNotIn("control-check.json", page)
            self.assertNotIn("pilot-summary.json", page)

    def test_pre_reading_admission_is_only_the_scored_result(self):
        from audit_report import recorded_admission

        self.assertEqual(recorded_admission(dict(eligible=True, blockers=[])), "符合")
        for record in ({}, dict(eligible=False), dict(eligible=True, blockers=["未核"])):
            self.assertEqual(recorded_admission(record), "未确认")

    def test_unique_pair_only(self):
        rows = [dict(id="P001", zh="修行", ja="修行"), dict(id="P002", zh="慈心", ja="慈心です")]
        claim = dict(id="P001", zh="慈心", ja="慈心〔じしん〕です")
        self.assertEqual(issue_location(claim, rows), "P002（双语引文定位，原回执记作 P001）")
        self.assertEqual(claim["id"], "P001")
        self.assertEqual(issue_location({**claim, "zh": "修行"}, rows), "P001")
        self.assertEqual(issue_location(claim, rows + [{**rows[1], "id": "P003"}]), "P001")
