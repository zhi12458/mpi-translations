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

    def test_major_quote_located_at_another_question(self):
        issue = {"reader": "sakana", "severity": "major", "ja": "川〔かわ〕を渡る。"}
        rows = [dict(id="P044", ja="朝です。"), dict(id="P072", ja="川を渡る。")]
        issue["paragraph"] = outcomes.locate_issue(issue, "P044", rows)
        self.data["issues"].append(issue)
        report = outcomes.evaluate(self.data, self.judgments())
        self.assertFalse(report["rows"][0]["passed"])
        self.assertTrue(report["rows"][1]["passed"])
        rows[0]["ja"] = rows[1]["ja"]
        self.assertEqual(outcomes.locate_issue(issue, "P044", rows), "P044")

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

    def test_understood_answer_does_not_clear_major_on_same_paragraph(self):
        old = outcomes.evaluate(self.data, self.judgments())
        self.data["issues"].append(dict(reader="sakana", severity="major", paragraph="P072"))
        new = outcomes.evaluate(self.data, self.judgments())
        result = outcomes.same_questions(old, new)
        self.assertEqual(result["after"]["answers_resolved"], 2)
        self.assertEqual(result["after"]["questions_passed"], 1)
        self.assertTrue(result["rows"][0]["after"]["answers_resolved"])
        self.assertFalse(result["rows"][0]["after"]["passed"])
        self.assertFalse(result["after"]["passed"])

    def test_same_questions_counts_distinct_paragraphs_and_feedback(self):
        old = outcomes.evaluate(self.data, self.judgments())
        new = copy.deepcopy(old)
        new["major"] = [{"paragraph": "P999"}, {"paragraph": "P999"}]
        new["passed"] = False
        result = outcomes.same_questions(old, new)
        self.assertEqual(result["after"]["major_reports"], 2)
        self.assertEqual(result["after"]["major_paragraphs"], ["P999"])
        self.assertEqual(result["after"]["questions_passed"], 2)
        self.assertFalse(result["after"]["passed"])
        for key in ("question", "expected"):
            bad = copy.deepcopy(old)
            r = bad["rows"][0]
            (r if key == "question" else r["dimensions"][0])[key] = "different"
            with self.assertRaisesRegex(ValueError, "criteria"):
                outcomes.same_questions(bad, new)

    def test_new_questions_have_no_retrospective_results(self):
        old = outcomes.evaluate(self.data, self.judgments())
        old["major"] = [dict(paragraph="P052", reader="sakana")]
        old["passed"] = False
        new = copy.deepcopy(old)
        new["major"] = []
        for key in ("P052", "P069", "P074"):
            row = dict(copy.deepcopy(old["rows"][0]), id=key, question=f"追加の問い{key[1:]}。")
            new["rows"].insert(-1, row)
        row["dimensions"][0]["sakana"]["status"] = "partial"
        row["passed"] = False
        result = outcomes.same_questions(old, new)
        self.assertEqual([r["id"] for r in result["rows"]], ["P072", "P044"])
        self.assertEqual(result["before"]["major_paragraphs"], ["P052"])
        self.assertEqual(result["after"]["major_paragraphs"], [])
        self.assertEqual(result["after"]["questions_passed"], 2)
        self.assertFalse(result["after"]["passed"])
        extra = result["additional"]
        self.assertEqual(extra["questions_passed"], 2)
        self.assertEqual(extra["answers_resolved"], 2)
        self.assertEqual([r["id"] for r in extra["rows"]], ["P052", "P069", "P074"])
        self.assertTrue(all("before" not in r for r in extra["rows"]))
        self.assertEqual(extra["rows"][-1]["after"]["dimensions"]["动作"]["sakana"], "partial")

    def test_new_questions_cannot_mask_changes_to_old_tasks(self):
        old = outcomes.evaluate(self.data, self.judgments())
        for change in (lambda rows: rows.pop(),
                       lambda rows: rows.reverse(),
                       lambda rows: rows[0].update(question="同じですか。"),
                       lambda rows: rows[0]["dimensions"][0].update(expected="新标准")):
            new = copy.deepcopy(old)
            new["rows"].insert(1, dict(new["rows"][0], id="P052", question="追加の質問です。"))
            change(new["rows"])
            with self.assertRaisesRegex(ValueError, "criteria"):
                outcomes.same_questions(old, new)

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
