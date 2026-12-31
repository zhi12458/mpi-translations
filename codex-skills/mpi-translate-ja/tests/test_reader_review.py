"""Synthetic reader comments and adjudications. Never contacts a model."""

import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reader_review as review
from official import save


class ReaderReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.end = self.root / "versions/end"
        save(self.end / "review-goals.json", dict(baseline="base", intermediate=["mid"]))
        save(self.end / "ledger.json", {})
        self.replies = {}
        for name in ("base", "mid", "end"):
            save(self.root / "versions" / name / "target.json", [
                dict(id="P1", zh="风停了。天晴了。", ja="風がやみました。晴れました。"),
                dict(id="P2", zh="明天。", ja="明日です。"),
            ])
            self.replies[name] = dict(rows=[], issues=[])
        issue = dict(id="J1", reader="sakana", severity="major", paragraph="P1",
                     ja="風〔かぜ〕が……晴れました", understood="風です。", reason="理解不全")
        self.replies["base"]["issues"] = [
            issue, dict(issue, severity="minor"),
            dict(issue, ja="明日です", paragraph="P2", reported_paragraph="P1"),
        ]
        self.history = dict(adjudicator="reviewer", cases=[
            dict(key=key, unit=unit, item=item, review=dict(decision="-", reason="复核依据"),
                 versions={k: ["-", quote] for k in self.replies})
            for key, unit, item, quote in [
                ("K1", "P1.2", "R2", "晴れました"), ("K2", "P2", "R6", "明日"),
                ("K3", "P1.1", "R2", "やみました"), ("K4", "J2", "R5", "明日"),
            ]
        ])
        self.enterContext(patch.object(review.history_ja, "compare", return_value=self.history))
        self.enterContext(patch.object(review, "evidence", side_effect=lambda r, n: self.replies[n]))
        self.enterContext(patch.object(review, "score_rows", side_effect=lambda root, rows: rows))
        save(self.end / "history.json", self.history)

    def doc(self):
        doc = review.template(self.root, "end")
        for row in doc["rows"]:
            row.update(topic="同一主题", cases=["K1" if row["paragraph"] == "P1" else "K2"],
                       kind="gap", disposition="resolved", rationale="读者对照后能说明原义")
        return doc

    def test_repeated_id_and_topic_keep_both_observations(self):
        doc = self.doc()
        save(self.end / "reader-review.json", doc)
        result = review.verify(self.root, "end")
        self.assertTrue(result["passed"])
        self.assertEqual(list(doc["evidence_sha256"]), ["base", "end"])
        self.assertEqual([r["index"] for r in result["rows"]], [1, 3])
        corrected = result["rows"][1]
        self.assertEqual(corrected["reported_paragraph"], "P1")
        self.assertEqual(corrected["linked"][0]["unit"], "P2")
        for change in (lambda r: r.pop(), lambda r: r.reverse(),
                       lambda r: r[1].update(reason="后改"), lambda r: r[1].update(id="J2")):
            bad = deepcopy(doc)
            change(bad["rows"])
            with self.assertRaises(ValueError):
                review.verify(self.root, "end", bad)

    def test_missing_links_and_wrong_locations_rejected(self):
        for kwargs in (dict(cases=[]), dict(cases=["K1", "K1"]), dict(cases=["?"]),
                       dict(cases=["K2"]), dict(cases=["K3"]), dict(anchor="不在本文"),
                       dict(kind="wrong"), dict(disposition=""), dict(rationale=" ")):
            with self.subTest(change=kwargs), self.assertRaises(ValueError):
                doc = self.doc()
                doc["rows"][0].update(kwargs)
                review.verify(self.root, "end", doc)
        doc = self.doc()
        doc["rows"][0].update(cases=["K1", "K3"], anchor="やみました", kind="risk")
        doc["rows"][1].update(cases=["K4"])
        self.assertTrue(review.verify(self.root, "end", doc)["passed"])

    def test_stale_reviews_and_changed_blind_read(self):
        doc = self.doc()
        self.history["adjudicator"] = "different"
        with self.assertRaisesRegex(ValueError, "独立"):
            review.verify(self.root, "end", doc)
        save(self.end / "history.json", self.history)
        with self.assertRaisesRegex(ValueError, "history_sha256"):
            review.verify(self.root, "end", doc)
        doc = self.doc()
        self.replies["base"]["rows"].append("changed recall")
        with self.assertRaisesRegex(ValueError, "evidence_sha256"):
            review.verify(self.root, "end", doc)

    def test_current_major_still_blocks_and_mid_read_included(self):
        save(self.root / "versions/mid/sakana.json", {})
        self.replies["mid"] = self.replies["end"] = self.replies["base"]
        result = review.verify(self.root, "end", self.doc())
        self.assertEqual(len(result["rows"]), 6)
        self.assertEqual(len(result["current_major"]), 2)
        self.assertFalse(result["passed"])

    def test_no_silent_resolution_of_remaining_or_pending_issues(self):
        for verdict in ("L", "M", "S", "U"):
            self.history["cases"][0]["review"]["decision"] = verdict
            save(self.end / "history.json", self.history)
            doc = self.doc()
            with self.assertRaisesRegex(ValueError, "不能关闭"):
                review.verify(self.root, "end", doc)
            state = "pending" if verdict == "U" else "open"
            doc["rows"][0]["disposition"] = state
            result = review.verify(self.root, "end", doc)
            self.assertFalse(result["passed"])
            self.assertEqual(len(result[state]), 1)
