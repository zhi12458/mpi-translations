"""Synthetic cases for the French V2 rubric. No network or manuscript required."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from scoring import READING, band, make_scope, reading_score, score


def rows():
    return [
        {"id": "P1", "zh": "甲，乙。", "units": ["甲，", "乙。"], "fr": "Un, deux.", "role": "title"},
        {"id": "P2", "zh": "丙。丁？", "fr": "Trois. Quatre ?"},
    ]


def review(source=None, *, applicable=None, issues=None, previous=None):
    source = rows() if source is None else source
    scope = make_scope(source, applicability=applicable)
    return dict(rows=source, scope_sha256=scope["scope_sha256"], target_sha256=scope["target_sha256"],
                coverage=[r["id"] for r in source], issues=issues or [], previous=previous,
                applicability=applicable, materials_complete=True, accuracy_assessable=True)


def finding(root="X", item="A1", unit="P1.1", severity="L", quote="Un", required=False):
    return dict(root=root, item=item, unit=unit, severity=severity, level=2, fr_quote=quote,
                reason="合成依据", suggestion="合成建议", required=required)


class FrenchScoringTest(unittest.TestCase):
    def test_bands(self):
        for counts, expected in [
            ((0, 0, 0, 0), None), ((2, 0, 0, 2), 0), ((3, 0, 0, 2), 20),
            ((9, 0, 3, 0), 20), ((10, 0, 3, 0), 40), ((20, 0, 2, 0), 60),
            ((19, 0, 2, 0), 40), ((9, 3, 0, 0), 40), ((10, 3, 0, 0), 60),
            ((20, 2, 0, 0), 80), ((19, 2, 0, 0), 60), ((1, 0, 0, 1), 0),
            ((100, 0, 0, 1), 40), ((2, 0, 1, 0), 60), ((1, 1, 0, 0), 80),
            ((12, 0, 0, 0), 100)]:
            self.assertEqual(band(*counts), expected, counts)
        for counts in ((0, 0, 0, 1), (2, 1, 1, 1), (1, -1, 0, 0), (1, True, 0, 0)):
            with self.assertRaises(ValueError):
                band(*counts)

    def test_scope_and_na(self):
        single = rows()[:1]
        before = score(review(single, applicable={"A3": {"ids": [], "reason": "无术语"}}))
        self.assertEqual(len(before["items"]), 12)
        self.assertEqual((before["A"], before["R"], before["T"]), (50, 50, 100))
        for item in ("A3", "R5"):
            self.assertEqual(before["items"][item]["band"], "N/A")
            self.assertTrue(before["items"][item]["reason"])
        self.assertEqual(before["items"]["R4"]["N"], 2)
        sc = make_scope(rows())
        self.assertEqual(sc["applicable"]["R5"], ["J1", "J2"])
        self.assertEqual(sc["applicable"]["R6"], ["P1", "P2"])
        self.assertEqual(sc["applicable"]["A1"], ["P1.1", "P1.2", "P2.1", "P2.2"])
        for bad in ([], [rows()[0]] * 2, [{**rows()[0], "units": ["甲"]}]):
            with self.assertRaises(ValueError):
                make_scope(bad)
        for spec in ({"ids": []}, {"ids": ["P3.1"], "reason": "缺术语"}):
            with self.assertRaises(ValueError):
                make_scope(rows(), applicability={"A3": spec})

    def test_one_root_one_item_and_largest_per_unit(self):
        issues = [finding(), finding("Y", severity="M"), finding(unit="P1.2", quote="deux"),
                  finding("Z", "R5", "J1", quote="Trois"), finding("V", "R6", "P2", quote="Quatre")]
        report = score(review(issues=issues))
        a1 = report["items"]["A1"]
        self.assertEqual((a1["N"], a1["L"], a1["M"], a1["score"]), (4, 1, 1, 6))
        self.assertEqual(report["required_roots"], ["Y"])
        self.assertEqual(report["items"]["R5"]["score"], 5.6)
        self.assertEqual(report["items"]["R6"]["score"], 4)
        with self.assertRaises(ValueError):
            score(review(issues=[finding(), finding(item="R2")]))

    def test_raw_preference_and_uncertainty(self):
        data = review(issues=[finding(severity="P"), finding("Y", "A2", severity="U", required=True)])
        data["raw_scores"] = {"A1": 8, "A2": 8, "T": 96}
        original = copy.deepcopy(data)
        report = score(data)
        self.assertEqual(data, original)
        self.assertEqual(report["raw_scores"], original["raw_scores"])
        self.assertEqual({v["item"] for v in report["corrections"]}, {"A1", "A2", "T"})
        self.assertEqual(report["T"], 100)
        self.assertEqual(report["items"]["A1"]["P"], 1)
        self.assertEqual(report["items"]["A2"]["U"], 1)
        self.assertTrue(report["provisional"])
        self.assertEqual(report["required_roots"], ["Y"])
        after = score(review(previous=report))
        self.assertFalse(after["eligible"])
        self.assertIn("Y", after["required_roots"])
        with self.assertRaises(ValueError):
            score({**data, "raw_scores": {"A1": 11}})

    def test_coverage_and_missing_information(self):
        prior = score(review())
        for changes in ({"coverage": ["P1"]}, {"accuracy_assessable": False}):
            report = score({**review(previous=prior), **changes})
            self.assertIsNone(report["T"])
            self.assertFalse(report["eligible"])
        self.assertFalse(score({**review(previous=prior), "materials_complete": False})["eligible"])
        missing = rows()
        missing[1]["fr"] = ""
        self.assertIsNone(score(review(missing, issues=[finding(item="A4", unit="P2.1", quote="")]))["T"])

    def test_invalid_evidence(self):
        for issue in (finding(quote="absent"), finding(unit="P2.1"), finding(item="R5"),
                      finding(item="R6", unit="P3"), finding(severity="P", required=True)):
            with self.assertRaises(ValueError):
                score(review(issues=[issue]))
        data = review()
        data["rows"][0]["fr"] += " !"
        with self.assertRaises(ValueError):
            score(data)
        with self.assertRaises(ValueError):
            score({**review(), "coverage": ["P1", "P1", "P2"]})

    def test_prior_report_is_bound_to_the_actual_findings(self):
        before = score(review(issues=[finding(severity="M")]))
        previous = json.loads(json.dumps(before))
        self.assertFalse(score(review(previous=previous))["eligible"])
        previous["required_roots"].clear()
        with self.assertRaises(ValueError):
            score(review(previous=previous))

    def test_merged_identifiers_and_hidden_fields(self):
        sample = [{"id": "P001+P002", "kind": "paragraph", "zh": "甲。乙。", "fr": "Un. Deux."}]
        scope = make_scope(sample)
        self.assertEqual(scope, make_scope([{**sample[0], "back": "内部核对"}]))
        data = review(sample, issues=[finding(unit="P001+P002.2", quote="Deux")])
        self.assertEqual(score(data)["issues"][0]["zh"], "乙。")

    def test_revision_and_trace(self):
        typo = dict(finding(item="T", unit="P2.2", quote="Quatre ?"), level=1)
        original = score(review(issues=[typo]))
        self.assertEqual(original["T"], 100)
        self.assertFalse(original["eligible"])
        newer = rows()
        newer[1]["fr"] = "Trois. Quatre\u202f?"
        attempt = review(newer, previous=original)
        self.assertFalse(score(attempt)["eligible"])
        attempt["resolved"] = [{"root": "X", "evidence": "核对了对应段"}]
        result = score(attempt)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["previous"]["target_sha256"], original["target_sha256"])
        self.assertNotEqual(result["target_sha256"], original["target_sha256"])
        with self.assertRaises(ValueError):
            score({**attempt, "resolved": [{"root": "X", "evidence": ""}]})
        with self.assertRaises(ValueError):
            score(review(issues=[finding(item="T")], previous=original) | {"resolved": attempt["resolved"]})
        with self.assertRaises(ValueError):
            score(review(previous=original, applicable={"A3": {"ids": [], "reason": "范围改变"}}))

    def test_recheck_and_thresholds(self):
        prior = score(review())
        self.assertFalse(prior["eligible"])
        self.assertTrue(score(review(previous=prior))["eligible"])
        def count(items):
            return score(review(previous=prior, issues=[
                finding(k + str(i), k, "P1.1" if i == 0 else "P1.2", quote="Un" if not i else "deux")
                for k in items for i in range(2)
            ]))
        observation = count(["R1", "R2", "R3", "R4"])
        self.assertEqual((observation["T"], observation["R"]), (84.8, 34.8))
        self.assertFalse(observation["R35_observation"])
        self.assertTrue(observation["eligible"])
        self.assertFalse(count(["A1", "A2", "A4"])["eligible"])
        self.assertFalse(count(["A1", "A2", "R1", "R2", "R3", "R4"])["eligible"])
        # Exact equality at both thresholds, without an outstanding required issue.
        issues = [finding(k + str(i), k, f"P1.{i + 1}")
                  for k in ("A1", "A2", "R1", "R2") for i in range(2)]
        issues.extend([finding("A4", "A4"), finding("R3", "R3")])
        boundary = score(review(previous=prior, issues=issues))
        self.assertEqual((boundary["T"], boundary["A"]), (80, 40))
        self.assertTrue(boundary["eligible"])

    def test_independent_reading(self):
        ratings = {name: {"score": 5, "location": "P1", "evidence": "Lecture claire."} for name in READING}
        self.assertEqual(reading_score(ratings)["points"], 25)
        self.assertTrue(reading_score(ratings)["trial_only"])
        for bad in (dict(score=True), dict(score=0), dict(evidence=""), dict(location="")):
            with self.assertRaises(ValueError):
                reading_score({**ratings, READING[0]: {**ratings[READING[0]], **bad}})

    def test_cli(self):
        cmd = [sys.executable, "-B", str(SCRIPTS / "scoring.py"), "score", "-"]
        done = subprocess.run(cmd, input=json.dumps(review()), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(done.stdout)["T"], 100)
        bad = subprocess.run(cmd, input="{}", capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertNotIn("Traceback", bad.stderr)
