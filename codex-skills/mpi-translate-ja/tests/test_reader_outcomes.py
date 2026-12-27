"""Offline comprehension checks on staged reader replies and synthetic receipts."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reader_outcomes as outcomes
import test_recall
from official import load, save


class Outcomes(unittest.TestCase):
    def setUp(self):
        fixture = test_recall.Recall()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.readers([
            {"id": "J002", "answer": "親しく接する。"},
            {"id": "J001", "answer": "幸せを願う。"},
        ])
        self.root, self.folder = fixture.root, fixture.folder
        self.data = outcomes.evidence(self.root, "v2")

    def judgments(self):
        doc = outcomes.template(self.data)
        for row in doc["rows"]:
            row["action"] = "retain"
            dim = row["dimensions"][0]
            dim.update(name="动作", expected="复述原文动作")
            for reader in outcomes.READERS:
                dim[reader].update(status="resolved", reason="回答所述动作一致")
        return doc

    def test_separate_dimensions_do_not_inherit_resolution(self):
        doc = self.judgments()
        dims = doc["rows"][0]["dimensions"]
        dims.append(dict(copy.deepcopy(dims[0]), name="对象", expected="能辨别对象"))
        for status in ("misread", "partial", "contradicted", "untested"):
            with self.subTest(status=status):
                dims[1]["gpt-dharma"].update(status=status, reason="尚未确认")
                report = outcomes.evaluate(self.data, doc)
                self.assertFalse(report["passed"])
                self.assertFalse(report["rows"][0]["passed"])
                self.assertTrue(report["rows"][0]["dimensions"][0]["passed"])
                self.assertTrue(report["rows"][1]["passed"])
                self.assertEqual(report["rows"][0]["action"], "retain")

    def test_major_blocks_same_question_and_whole_text(self):
        issue = {"reader": "sakana", "severity": "major", "paragraph": "P072"}
        self.data["issues"].append(issue)
        doc = self.judgments()
        report = outcomes.evaluate(self.data, doc)
        self.assertFalse(report["passed"])
        self.assertFalse(report["rows"][0]["passed"])
        doc["rows"][0]["issues"] = []
        with self.assertRaisesRegex(ValueError, "feedback changed"):
            outcomes.evaluate(self.data, doc)
        issue["paragraph"] = "P999"
        report = outcomes.evaluate(self.data, self.judgments())
        self.assertFalse(report["passed"])
        self.assertTrue(all(r["passed"] for r in report["rows"]))

    def test_no_omitted_question_or_missing_dimension(self):
        for change in (lambda rows: rows.pop(),
                       lambda rows: rows.reverse(),
                       lambda rows: rows[0].update(action="pass"),
                       lambda rows: rows[0].update(dimensions=[]),
                       lambda rows: rows[0]["dimensions"].append(rows[0]["dimensions"][0])):
            doc = self.judgments()
            change(doc["rows"])
            with self.assertRaises(ValueError):
                outcomes.evaluate(self.data, doc)

    def test_quotes_and_reasons_for_each_reader(self):
        self.data["rows"][0]["sakana"] = "仲良くします。"
        for change in (dict(quote="親しく接する。"), dict(quote="幸せを願う。"),
                       dict(reason=" "), dict(quote=""), dict(status="retain")):
            doc = self.judgments()
            doc["rows"][0]["dimensions"][0]["sakana"].update(change)
            with self.assertRaises(ValueError):
                outcomes.evaluate(self.data, doc)
        doc = self.judgments()
        del doc["rows"][0]["dimensions"][0]["gpt-dharma"]
        with self.assertRaises(ValueError):
            outcomes.evaluate(self.data, doc)

    def test_digests_and_verified_original_replies(self):
        for key in ("target_sha256", "evidence_sha256"):
            doc = self.judgments()
            doc[key] = "other"
            with self.assertRaisesRegex(ValueError, "stale"):
                outcomes.evaluate(self.data, doc)
        save(self.folder / "reader-judgments.json", self.judgments())
        self.assertTrue(outcomes.check_outcomes(self.root, "v2")["passed"])
        path = self.folder / "gpt-dharma.json"
        changed = load(path)
        changed["result"]["recall"][0]["answer"] += "追加"
        save(path, changed)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            outcomes.check_outcomes(self.root, "v2")

    def test_cli_can_fail_closed_without_losing_the_report(self):
        doc = self.judgments()
        doc["rows"][0]["dimensions"][0]["sakana"]["status"] = "partial"
        save(self.folder / "reader-judgments.json", doc)
        result = subprocess.run(
            [sys.executable, outcomes.__file__, str(self.root), "v2", "--require-pass"],
            text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(json.loads(result.stdout)["passed"])
