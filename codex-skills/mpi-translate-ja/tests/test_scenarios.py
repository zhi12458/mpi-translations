"""Local synthetic evidence only."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from scenarios import READERS, evaluate, prompts, sha, template, track


class ScenarioTests(unittest.TestCase):
    def setUp(self):
        self.plan = dict(baseline="old", sessions={
            "open": dict(paragraphs=["P1", "P2"], items=[
                dict(id="chain", anchors=["P1.1", "P2.1"], question="どのような話ですか。",
                     criteria={"scope": "区分两段对象", "word": "说明词义"}),
                dict(id="new", anchors=["P2.1"], question="別の例はありますか。", criteria={"act": "新例"}),
            ]),
            "given": dict(paragraphs=["P2"], items=[
                dict(id="given", anchors=["P2.1"], question="どうしますか。", criteria={"act": "具体行动"}),
            ]),
        }, risks=[
            dict(id="one", topic="两段连读", links=["K1", "K2"], tests=["chain/scope"],
                 origin="prior/sakana/J5#3"),
            dict(id="two", topic="第一段词义", links=["K3"], tests=["chain/word"]),
        ])
        self.answers = {k: {r: k + r for r in READERS} for k in ("chain", "new", "given")}
        self.judgments = {
            row["id"]: {dim: {r: dict(status="resolved", quote=row["id"] + r, reason="理由") for r in READERS}
                        for dim in row["criteria"]}
            for session in self.plan["sessions"].values() for row in session["items"]
        }
        self.prior = [dict(version="prior", reader="sakana", id="J5", index=3,
                           disposition="pending", cases=["K1"])]
        self.old = dict(targets={"old": "a"}, cases=[
            dict(key="K" + str(n), unit=unit, item="R2", versions={"old": ["-", q]})
            for n, (unit, q) in enumerate([("P1.1", "雨が降る"), ("P2.1", "傘をさす"), ("P1.1", "雨雲")], 1)
        ])
        self.current = dict(
            targets={"old": "a", "new": "b"}, adjudicator="judge",
            prior_history_sha256=sha(json.dumps(self.old, sort_keys=True, ensure_ascii=False,
                                                separators=(",", ":")).encode()),
            cases=[dict(r, key="C" + r["key"], review=dict(decision="-", reason="复核")) for r in self.old["cases"]])
        self.decisions = template(self.plan, self.old, self.current)
        for d in self.decisions.values():
            d.update(disposition="resolved", rationale="两组回答和审议相符")

    def result(self):
        return evaluate(self.plan, self.answers, self.judgments, target_sha256="t")

    def review(self):
        return track(self.plan, self.result(), self.old, self.current, self.decisions, self.prior)

    def test_order_and_hidden_criteria(self):
        self.assertEqual(list(prompts(self.plan, "open").values()), ["どのような話ですか。", "別の例はありますか。"])
        self.plan["sessions"]["open"]["paragraphs"].pop()
        with self.assertRaises(ValueError):
            self.result()

    def test_duplicate_ids_and_missing_roles(self):
        self.answers["chain"].pop("sakana")
        with self.assertRaises(ValueError):
            self.result()
        self.plan["sessions"]["given"]["items"][0]["id"] = "new"
        with self.assertRaises(ValueError):
            prompts(self.plan, "open")

    def test_cannot_reuse_quote_from_prompted_test(self):
        self.judgments["new"]["act"]["sakana"]["quote"] = "givensakana"
        with self.assertRaises(ValueError):
            self.result()

    def test_given_does_not_clear_open(self):
        self.judgments["new"]["act"]["sakana"]["status"] = "partial"
        report = self.result()
        self.assertEqual(report["failed"], ["new"])
        self.assertEqual(report["passed"], 2)
        self.assertFalse(report["overall"])
        self.assertTrue(report["sessions"]["given"]["overall"])
        self.assertTrue(self.review()["overall"])  # The registered historical concerns are a separate check.

    def test_anchor_and_cause_are_independent(self):
        self.assertTrue(self.review()["overall"])
        self.decisions["one"]["links"]["K1"] = "CK3"
        with self.assertRaises(ValueError):
            self.review()
        self.decisions["one"]["links"] = {"K1": "CK1"}
        with self.assertRaises(ValueError):
            self.review()

    def test_no_silent_close_if_older_issue_missing(self):
        self.prior.append(dict(self.prior[0], index=4))
        with self.assertRaises(ValueError):
            self.review()

    def test_long_quote_covering_two_causes_does_not_merge_them(self):
        self.current["cases"][0]["versions"] = {"old": ["-", "雨雲から雨が降る"]}
        self.decisions["two"]["links"]["K3"] = "CK1"
        with self.assertRaises(ValueError):
            self.review()

    def test_unrelated_prompt_cannot_close_cross_paragraph_risk(self):
        self.plan["risks"][0]["tests"] = ["given"]
        with self.assertRaises(ValueError):
            self.review()

    def test_failed_dimension_does_not_imply_other_failure(self):
        self.judgments["chain"]["word"]["sakana"]["status"] = "unknown"
        with self.assertRaises(ValueError):
            self.review()
        self.decisions["two"]["disposition"] = "pending"
        self.assertEqual(self.review()["pending"], ["two"])
        self.assertFalse(self.review()["overall"])

    def test_second_anchor_open_or_previous_chain_changed(self):
        self.current["cases"][1]["review"]["decision"] = "U"
        with self.assertRaises(ValueError):
            self.review()
        self.decisions["one"]["disposition"] = "open"
        self.assertEqual(self.review()["open"], ["one"])
        self.old["cases"][0]["key"] = "changed"
        with self.assertRaises(ValueError):
            self.review()


if __name__ == "__main__":
    unittest.main()
