"""Group-level comparisons preserve the reader evidence and the original acceptance rules."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import recall_metrics
import reader_outcomes as outcomes
import test_reader_outcomes
from official import save


class RecallMetrics(unittest.TestCase):
    def setUp(self):
        ids = [f"P{i:03}" for i in range(1, 11)]
        self.groups = {"original": ids[:7], "added": ids[7:]}
        self.data = dict(target_sha256="draft", issues=[], rows=[
            {"id": k, "question": "どんな場面ですか。", "sakana": "朝", "gpt-dharma": "朝"} for k in ids
        ])

    def result(self, statuses=None):
        doc = outcomes.template(self.data)
        for row in doc["rows"]:
            row["action"] = "retain"
            dim = row["dimensions"][0]
            dim.update(name="时间", expected="上午")
            for reader in outcomes.READERS:
                dim[reader].update(status="resolved", reason="提到早晨")
            if row["id"] in ("P001", "P008"):
                dim = dict(copy.deepcopy(dim), name="例子", expected="日常实例")
                row["dimensions"].append(dim)
                status = (statuses or {}).get(row["id"], "resolved")
                dim["sakana"].update(status=status, reason="例子判断 " + status)
        return outcomes.evaluate(self.data, doc)

    def test_group_counts_preserve_dimensions_without_counting_a_question_twice(self):
        old = self.result({"P001": "partial", "P008": "misread"})
        self.data["issues"] = [
            dict(reader=r, paragraph="P003", severity="major", reason="同段疑问")
            for r in outcomes.READERS
        ]
        new = self.result({"P008": "untested"})
        metrics = recall_metrics.build(old, new, self.groups)
        group = metrics["groups"]["original"]
        self.assertEqual((group["questions"], group["dimensions"]), (7, 8))
        self.assertEqual(group["after"]["answers_resolved"], 7)
        self.assertEqual(group["after"]["questions_passed"], 6)
        self.assertEqual(group["change"]["questions_passed"], 0)
        self.assertEqual(group["change"]["readers"]["sakana"]["partial"], -1)
        self.assertEqual(group["change"]["readers"]["gpt-dharma"]["resolved"], 0)
        self.assertEqual(metrics["groups"]["added"]["after"]["questions_passed"], 2)
        self.assertEqual(metrics["total"]["after"]["questions_passed"], 8)
        self.assertEqual(metrics["total"]["before"]["answers_resolved"], 8)
        self.assertEqual(metrics["total"]["after"]["answers_resolved"], 9)
        rows = metrics["rows"]
        self.assertEqual(rows[0]["changed_dimensions"], {"例子": ["sakana"]})
        self.assertEqual(rows[2]["change"], dict(answers_resolved=0, passed=-1))
        self.assertEqual(len(rows[2]["after"]["major"]), 2)
        self.assertEqual(rows[7]["after"]["reasons"]["例子"]["sakana"], "例子判断 untested")
        self.assertEqual(rows[7]["before"]["dimensions"]["例子"]["sakana"], "misread")
        self.assertEqual(rows[7]["after"]["dimensions"]["例子"]["sakana"], "untested")

    def test_other_paragraphs_still_block_full_text(self):
        old = self.result()
        self.data["issues"] = [dict(reader="sakana", paragraph="P099", severity="major")]
        metrics = recall_metrics.build(old, self.result(), self.groups)
        self.assertEqual(metrics["total"]["after"]["questions_passed"], 10)
        self.assertFalse(metrics["after"]["passed"])
        self.assertEqual(metrics["after"]["major_paragraphs"], ["P099"])

    def test_requires_exact_criteria_and_order(self):
        old = self.result()
        for change in (lambda rows: rows.reverse(), lambda rows: rows.pop(),
                       lambda rows: rows.append(dict(rows[1], id="P999")),
                       lambda rows: rows[0].update(question="何ですか。"),
                       lambda rows: rows[0]["dimensions"].reverse(),
                       lambda rows: rows[0]["dimensions"][0].update(expected="另一个判据")):
            new = copy.deepcopy(old)
            change(new["rows"])
            with self.assertRaises(ValueError):
                recall_metrics.build(old, new, self.groups)

    def test_groups_must_partition_ids_in_original_order(self):
        old = self.result()
        added = self.groups["added"]
        for keys in ([], "P008", added[::-1], added[:2], ["P007", *added],
                     [*added, "P010"], [*added, "P999"]):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                recall_metrics.build(old, old, dict(self.groups, added=keys))

    def test_cli_checks_archived_receipts(self):
        fx = test_reader_outcomes.Outcomes()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        save(fx.folder / "reader-judgments.json", fx.judgments())
        path = fx.root / "groups.json"
        save(path, dict(first=["P072"], second=["P044"]))
        args = [sys.executable, recall_metrics.__file__, str(fx.root), "v2", "v2", "--groups", str(path)]
        proc = subprocess.run(args, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["total"]["change"]["questions_passed"], 0)
        save(path, dict(first=["P072"]))
        proc = subprocess.run(args, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertFalse(proc.stdout)

    def blind_fixture(self, new=None):
        rows = self.result()["rows"]
        criteria = {row["id"]: {d["name"]: d["expected"] for d in row["dimensions"]} for row in rows}
        raw = {"old": self.data, "new": new or self.data}
        key, tests = recall_metrics.blind_tasks(raw, criteria, "registered")
        verdict = {"tests": [
            {"pid": test["pid"], "options": {
                code: {name: dict(support=text, counter="", gap="", reason="该句已说明")
                       for name in test["criteria"]}
                for code, text in test["responses"].items()
            }} for test in tests
        ]}
        return key, tests, verdict

    def test_mask_merges_identical_answers_only_within_question(self):
        changed = copy.deepcopy(self.data)
        changed["issues"] = [{"paragraph": "P001", "reader": "gpt-dharma", "reason": "SECRET"}]
        changed["rows"][0]["sakana"] = "朝早く"
        key, tests, verdict = self.blind_fixture(changed)
        self.assertEqual(len(key), 10)
        self.assertEqual(sorted(len(x) for x in key["P001"].values()), [1, 3])
        self.assertEqual(len(key["P002"]["A"]), 4)
        for hidden in ("SECRET", "gpt-dharma", "sakana", "old", "new", "issues", "draft"):
            self.assertNotIn(hidden, json.dumps(tests))
        self.assertEqual((key, tests), self.blind_fixture(changed)[:2])
        decoded = recall_metrics.blind_results(key, tests, verdict)
        self.assertEqual([len(decoded[v]) for v in ("old", "new")], [24, 24])
        quote = next(x["answer"] for x in decoded["new"]
                     if x["id"] == "P001" and x["role"] == "sakana")
        self.assertEqual(quote, "朝早く")

    def test_mask_rejects_extra_scenarios_or_different_questions(self):
        for change in (lambda rows: rows.append(dict(rows[-1], id="P099")),
                       lambda rows: rows.append(rows[-1]), lambda rows: rows.reverse(),
                       lambda rows: rows[0].update(question="何か新しい例はありますか。"),
                       lambda rows: rows[0].update(sakana="")):
            changed = copy.deepcopy(self.data)
            change(changed["rows"])
            with self.assertRaises(ValueError):
                self.blind_fixture(changed)

    def test_counterevidence_differs_from_missing_support(self):
        key, tests, verdict = self.blind_fixture()
        for support, counter, gap, level in (("朝", "", "", "resolved"),
                                            ("朝", "", "未交代条件", "partial"),
                                            ("", "", "未答此维度", "untested"),
                                            ("", "朝", "", "misread")):
            rubric = verdict["tests"][0]["options"]["A"]["时间"]
            rubric.update(support=support, counter=counter, gap=gap)
            result = recall_metrics.blind_results(key, tests, verdict)
            self.assertEqual(result["old"][0]["level"], level)
            self.assertEqual(result["new"][0]["level"], level)

    def test_requires_real_quotes_and_complete_explanations(self):
        for change in (dict(support="去年"), dict(counter="昨日"), dict(gap=" "),
                       dict(reason=""), dict(support=""), dict(level="resolved")):
            key, tests, verdict = self.blind_fixture()
            verdict["tests"][0]["options"]["A"]["时间"].update(change)
            with self.assertRaises(ValueError):
                recall_metrics.blind_results(key, tests, verdict)
        for change in (lambda rows: rows.pop(), lambda rows: rows.reverse(),
                       lambda rows: rows[0]["options"].pop("A"),
                       lambda rows: rows[0]["options"]["A"].pop("例子")):
            key, tests, verdict = self.blind_fixture()
            change(verdict["tests"])
            with self.assertRaises(ValueError):
                recall_metrics.blind_results(key, tests, verdict)

    def test_formal_downgrade_and_same_paragraph_major_are_separate(self):
        blind = recall_metrics.blind_results(*self.blind_fixture())
        old = self.result()
        self.data["issues"] = [dict(reader="sakana", paragraph="P003", severity="major")]
        new = self.result({"P008": "partial"})
        result = recall_metrics.audit_answers({"old": old, "new": new}, blind, self.groups)
        self.assertEqual(result["counts"]["new"], dict(blind_resolved=10, answers_resolved=9, passed=8))
        self.assertEqual(result["disagreements"],
                         [dict(version="new", id="P008", role="sakana", name="例子")])
        self.assertEqual(result["regressions"],
                         [dict(id="P008", role="sakana", name="例子", modes=["official"])])
        self.assertEqual([r["id"] for r in result["rows"] if r["lost_pass"]], ["P003", "P008"])
        self.assertEqual(len(result["rows"][2]["status"]["new"]["major"]), 1)
        evidence = result["rows"][7]["checks"][2]["evidence"]["new"]
        self.assertEqual(evidence["official"]["reason"], "例子判断 partial")
        self.assertEqual(evidence["blind"]["support"], "朝")
        self.assertEqual(evidence["blind"]["reason"], "该句已说明")

    def test_no_unregistered_results_or_silent_upgrades(self):
        original = {"old": self.result(), "new": self.result()}
        for change in (lambda rows: rows.append(dict(rows[0], id="P999")),
                       lambda rows: rows.append(rows[0]), lambda rows: rows.pop(),
                       lambda rows: rows[0].update(answer="朝日", support="朝日", expected="丢失"),
                       lambda rows: rows[0].update(answer="夜", support="夜"),
                       lambda rows: rows[0].update(gap="缺少必要证据")):
            blind = recall_metrics.blind_results(*self.blind_fixture())
            change(blind["new"])
            with self.assertRaises(ValueError):
                recall_metrics.audit_answers(original, blind, self.groups)
