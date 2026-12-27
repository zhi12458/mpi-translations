"""An off-by-ID review must remain attributable to its actual quoted paragraph."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_report import issue_location


class TestReviewCitations(unittest.TestCase):
    def test_unique_pair_only(self):
        rows = [dict(id="P001", zh="修行", ja="修行"), dict(id="P002", zh="慈心", ja="慈心です")]
        claim = dict(id="P001", zh="慈心", ja="慈心〔じしん〕です")
        self.assertEqual(issue_location(claim, rows), "P002（双语引文定位，原回执记作 P001）")
        self.assertEqual(claim["id"], "P001")
        self.assertEqual(issue_location({**claim, "zh": "修行"}, rows), "P001")
        self.assertEqual(issue_location(claim, rows + [{**rows[1], "id": "P003"}]), "P001")
