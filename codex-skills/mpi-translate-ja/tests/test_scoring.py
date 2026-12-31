"""Offline tests only. Invented fragments below have no standing as approved translations."""

import importlib.util
import json
import unittest
from copy import deepcopy
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "scripts" / "scoring.py"
spec = importlib.util.spec_from_file_location("scoring", MODULE)
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

ROWS = [
    {"id": "P001", "zh": "题", "ja": "題"},
    {"id": "P002", "zh": "等一等，别走。好？", "ja": "待って。いいですか。"},
    {"id": "P003", "zh": "答：“好。”", "ja": "「はい」と答えた。"},
]


def found(root="F1", unit="P002.1", item="A1", severity="L", quote="待って", required=False):
    return dict(
        root=root,
        unit=unit,
        item=item,
        severity=severity,
        ja_quote=quote,
        level=2,
        reason="测试依据",
        suggestion="测试建议",
        required=required,
    )


def review(rows, issues=(), *, applicability=None, **changes):
    scope = s.make_scope(rows, applicability=applicability)
    return {
        **{k: scope[k] for k in ("scope_sha256", "target_sha256")},
        "coverage": scope["paragraphs"],
        "materials_complete": True,
        "accuracy_assessable": True,
        "strengths": ["P001 简洁。"],
        "issues": list(issues),
        **changes,
    }


def restore_connections(data):
    """Read the prompt as a reviewer would, without re-splitting the source."""
    by_id = {r["id"]: [text for _, text in r["zh"]] for r in data["source_and_translation"]}

    def sentence(p, i):
        parts = by_id[p]
        if p not in data["sentence_map"]:
            return parts[i - 1].strip()
        ref = data["sentence_map"][p][i - 1]
        return ref if isinstance(ref, str) else "".join(parts[n - 1] for n in ref).strip()

    return {
        j: [p, sentence(p, i), q, sentence(q, k)]
        for j, (p, i, q, k) in data["connections"].items()
    }


class ScoringTest(unittest.TestCase):
    def test_strict_boundaries_lowest_band_and_NA(self):
        for n, l, m, severe, expected in [
            (0, 0, 0, 0, None),
            (1, 0, 0, 0, 100),
            (1, 0, 0, 1, 0),
            (2, 0, 0, 2, 0),
            (4, 0, 0, 2, 20),
            (100, 0, 0, 1, 40),
            (1, 1, 0, 0, 80),
            (2, 2, 0, 0, 60),
            (9, 3, 0, 0, 40),
            (10, 3, 0, 0, 60),
            (20, 2, 0, 0, 80),
            (19, 2, 0, 0, 60),
            (9, 0, 3, 0, 20),
            (10, 0, 3, 0, 40),
            (19, 0, 2, 0, 40),
            (20, 0, 2, 0, 60),
            (100, 0, 1, 0, 60),
            (10, 4, 4, 1, 20),
        ]:
            with self.subTest(n=n, light=l, obvious=m, severe=severe):
                self.assertEqual(s.band(n, l, m, severe), expected)
        for params in [(0, 0, 0, 1), (3, 1, 1, 2), (4, -2, 1, 3), (3.2, 0, 0, 0)]:
            with self.assertRaises(ValueError):
                s.band(*params)

    def test_explicit_semantic_units_do_not_inflate_R5(self):
        rows = deepcopy(ROWS)
        rows[1]["units"] = ["等一等，", "别走。", "好？"]
        sc = s.make_scope(rows)
        self.assertEqual((len(sc["units"]), len(sc["joins"]), len(sc["paragraphs"])), (5, 3, 3))
        self.assertEqual(sc["joins"]["J2"], ["P002", "等一等，别走。", "P002", "好？"])
        self.assertEqual(sc["units"]["P003.1"], "答：“好。”")
        rows[1]["units"] = ["等一等，", "好？"]
        with self.assertRaisesRegex(ValueError, "逐字"):
            s.make_scope(rows)
        with self.assertRaisesRegex(ValueError, "重复"):
            s.make_scope([*ROWS, ROWS[0]])

    def test_connections_and_paragraph_items(self):
        issues = [found("F1", "J2", "R5"), found("F2", "P002", "R6")]
        a = s.score(ROWS, review(ROWS, issues))
        self.assertEqual(
            (a["items"]["A1"]["N"], a["items"]["R5"]["N"], a["items"]["R6"]["N"]), (4, 3, 3)
        )
        self.assertEqual((a["A"], a["R"], a["T"]), (50, 47.6, 97.6))
        self.assertEqual(a["issues"][0]["zh"], "等一等，别走。 → 好？")
        self.assertEqual(a["grade"], "优秀")
        self.assertFalse(a["eligible"])
        b = s.score(ROWS, review(ROWS, issues, unchanged_verified=True))
        self.assertTrue(b["eligible"])
        self.assertIn("97.6/100", s.markdown(b))

    def test_no_applicable_units_explicit_or_automatic(self):
        rows = ROWS[:1]
        narrow = {"A3": {"ids": [], "reason": "单字题名，未涉及术语"}}
        result = s.score(rows, review(rows, applicability=narrow), applicability=narrow)
        for k in ("A3", "R5"):
            self.assertEqual(result["items"][k]["band"], "N/A")
            self.assertEqual(result["items"][k]["score"], s.RUBRIC[k][1])
            self.assertTrue(result["items"][k]["reason"])
        self.assertEqual(result["T"], 100)
        with self.assertRaisesRegex(ValueError, "依据"):
            s.make_scope(rows, applicability={"A1": {"ids": [], "reason": ""}})

    def test_same_cause_one_item_highest_degree_per_affected_unit(self):
        issues = [
            found("F1"),
            found("F2", severity="M"),
            found("F2", severity="M"),
            found("F2", "P002.2", severity="S", quote="いいですか"),
        ]
        result = s.score(ROWS, review(ROWS, issues))
        a = result["items"]["A1"]
        self.assertEqual((a["N"], a["L"], a["M"], a["S"], a["score"]), (4, 0, 1, 1, 4.0))
        self.assertEqual(result["required_roots"], ["F2"])
        with self.assertRaisesRegex(ValueError, "跨项"):
            s.score(ROWS, review(ROWS, [found(), found(item="R1")]))

    def test_no_unearned_pass_on_missing_critical_items_or_proofreading(self):
        cases = [
            found(severity="U", required=True),
            found(item="B"),
            found(severity="M"),
            found(severity="S"),
            found(required=True),
        ]
        for f in cases:
            with self.subTest(f=f):
                a = s.score(ROWS, review(ROWS, [f], unchanged_verified=True))
                self.assertFalse(a["eligible"])
                self.assertGreater(a["T"], 80)
                self.assertEqual(a["required_roots"], ["F1"])
                if f["item"] == "B" or f["severity"] == "U":
                    self.assertEqual(a["T"], 100)
        a = s.score(ROWS, review(ROWS, [found(severity="P"), found("F2", severity="U")]))
        self.assertTrue(a["provisional"])
        self.assertEqual((a["items"]["A1"]["P"], a["items"]["A1"]["U"]), (1, 1))
        self.assertTrue(a["items"]["A1"]["provisional"])
        self.assertIsNone(a["grade"])

    def test_no_definitive_score_on_missing_evidence(self):
        for kw in [{"coverage": ["P001", "P003"]}, {"accuracy_assessable": False}]:
            a = s.score(ROWS, review(ROWS, unchanged_verified=True, **kw))
            self.assertIsNone(a["T"])
            self.assertFalse(a["eligible"])
            self.assertTrue(a["provisional"])
            self.assertNotIn("100%", s.markdown(a))
        a = s.score(ROWS, review(ROWS, materials_complete=False, unchanged_verified=True))
        self.assertTrue(a["provisional"])
        self.assertFalse(a["eligible"])
        rows = deepcopy(ROWS)
        rows[1]["ja"] = ""
        a = s.score(rows, review(rows, [found(item="A4", severity="S", quote="")]))
        self.assertIsNone(a["T"])
        self.assertIn("日译缺段", s.markdown(a))

    def test_fail_on_wrong_evidence(self):
        for review_data in [
            review(ROWS, [found(quote="不存在")]),
            review(ROWS, [found(unit="P001.8")]),
            review(ROWS, [found(unit="P001.1", item="R5")]),
            review(ROWS, [found(severity="P", required=True)]),
            review(ROWS, coverage=["P001", "P001"]),
            review(ROWS, coverage=["Pxxx"]),
            review(ROWS, [found()], coverage=["P001"]),
            review(ROWS, target_sha256="another version"),
        ]:
            with self.assertRaises(ValueError):
                s.score(ROWS, review_data)

    def test_unresolved_cannot_disappear_and_no_scope_switch(self):
        a = s.score(ROWS, review(ROWS, [found(severity="M")]))
        rows = deepcopy(ROWS)
        rows[1]["ja"] = "確認しました。"
        b = s.score(rows, review(rows), previous=a)
        self.assertEqual(b["required_roots"], ["F1"])
        self.assertFalse(b["eligible"])
        c = s.score(rows, review(rows, resolved=["F1"]), previous=b)
        self.assertTrue(c["eligible"])
        with self.assertRaisesRegex(ValueError, "冲突"):
            s.score(rows, review(rows, resolved=["NO_SUCH_ISSUE"]), previous=b)
        with self.assertRaisesRegex(ValueError, "版本"):
            s.score(rows, review(ROWS), previous=a)
        for modified in [
            dict(rows[1], units=["等一等，", "别走。", "好？"]),
            dict(rows[1], zh="原文有改动。"),
        ]:
            edited = [rows[0], modified, rows[2]]
            with self.assertRaisesRegex(ValueError, "计数"):
                s.score(edited, review(edited), previous=a)
        with self.assertRaisesRegex(ValueError, "规则版本"):
            s.score(rows, review(rows), previous={**a, "rule_version": "old"})

    def test_thresholds_and_readability_observation(self):
        def report(codes):
            issues = [
                found(k, item=k, unit="P002" if k == "R6" else "J2" if k == "R5" else "P002.1")
                for k in codes
            ]
            return s.score(ROWS, review(ROWS, issues, unchanged_verified=True))

        all_light = report(s.RUBRIC)
        self.assertEqual((all_light["A"], all_light["R"], all_light["T"]), (40, 40, 80))
        self.assertTrue(all_light["eligible"])
        issues = [found(k, item=k) for k in ("A1", "A2", "A3", "A4", "A5", "A6")]
        issues.append(found("extra", "P002.2", item="A1", quote="いいですか"))
        low_a = s.score(ROWS, review(ROWS, issues, unchanged_verified=True))
        self.assertGreater(low_a["T"], 80)
        self.assertFalse(low_a["eligible"])
        self.assertLess(low_a["A"], 40)
        issues = [
            found(k + i, u, item=k, quote=q)
            for k in ("R1", "R2", "R3", "R4")
            for i, u, q in [("a", "P002.1", "待って"), ("b", "P002.2", "いいですか")]
        ]
        below_35 = s.score(
            ROWS, review(ROWS, issues + [found("F", unit="P002", item="R6")], unchanged_verified=True)
        )
        self.assertEqual(below_35["R"], 33.8)
        self.assertFalse(below_35["R35_observation"])
        self.assertTrue(below_35["eligible"])
        fail = s.score(
            ROWS,
            review(
                ROWS, [*issues, *[found(k, item=k) for k in ("A1", "A2", "A4")]], unchanged_verified=True
            ),
        )
        self.assertFalse(fail["eligible"])
        self.assertEqual(fail["grade"], "基本合格")

    def test_reader_scores_separate_and_evidenced(self):
        ratings = {k: {"location": "P001", "evidence": "说明", "score": 4} for k in s.READING}
        a = s.reading_score(ratings)
        self.assertEqual(a["points"], 20)
        self.assertTrue(a["trial_only"])
        ratings[s.READING[0]]["score"] = 6
        with self.assertRaises(ValueError):
            s.reading_score(ratings)

    def test_prompt_only_exposes_bilingual_inputs(self):
        rows = [
            dict(r, english="EN-SECRET", bridge="UNSEEN", earlier="OLD-REVIEW",
                 backtranslations="BACK", analysis="ANALYSIS")
            for r in ROWS
        ]
        prompt = s.review_prompt(rows, terminology=[{"zh": "题", "ja": "題"}])
        for value in ("EN-SECRET", "UNSEEN", "OLD-REVIEW", "BACK", "ANALYSIS"):
            self.assertNotIn(value, prompt)
        data = json.loads(prompt.split("本次输入\n")[-1])
        self.assertEqual(data["scope_sha256"], s.make_scope(ROWS)["scope_sha256"])
        self.assertEqual(data["source_and_translation"][0]["zh"], [["P001.1", "题"]])

    def test_review_prompt_covers_accuracy_before_readability_and_keeps_uncertainty(self):
        instructions = s.review_prompt(ROWS).split("本次输入\n")[0]
        order = [instructions.index(item) for item in s.RUBRIC]
        self.assertEqual(order, sorted(order))
        self.assertIn("逐个命题", instructions)
        self.assertIn("完整题名", instructions)
        self.assertIn("P 和 U 均不扣分", instructions)
        self.assertIn("待核疑问记 U 并设 required 为 true", instructions)

    def test_connection_index_is_lossless_without_repeating_source(self):
        rows = deepcopy(ROWS)
        rows[1]["split"] = "等一等，｜别走。｜好？"
        rows.append({"id": "Q.7", "zh": "答。答。", "ja": "返事。返事。"})
        limits = {"R5": {"ids": ["J2", "J5"], "reason": "检查指定衔接点"}}
        scope = s.make_scope(rows, applicability=limits)
        prompt = s.review_prompt(rows, applicability=limits)
        data = json.loads(prompt.split("本次输入\n")[-1])
        self.assertEqual(data["sentence_map"], {"P002": [[1, 2], [3]]})
        self.assertEqual(
            data["connections"],
            {
                "J1": ["P001", 1, "P002", 1],
                "J2": ["P002", 1, "P002", 2],
                "J3": ["P002", 2, "P003", 1],
                "J4": ["P003", 1, "Q.7", 1],
                "J5": ["Q.7", 1, "Q.7", 2],
            },
        )
        self.assertEqual(restore_connections(data), scope["joins"])
        self.assertEqual(prompt.count("等一等，"), 1)
        self.assertEqual(data["applicability_exceptions"], limits)
        for key in ("scope_sha256", "target_sha256"):
            self.assertEqual(data[key], scope[key])

    def test_manual_sentence_boundaries_and_exact_whitespace_fallback(self):
        rows = [
            {
                "id": "A",
                "zh": "甲 乙丙丁。戊己",
                "ja": "甲乙。丙。丁。戊己。",
                "units": ["甲乙", "丙丁。", "戊", "己"],
                "sentences": ["甲 乙", "丙", "丁。", "戊己"],
            },
            {"id": "B", "zh": "　甲。　乙！", "ja": "甲。乙！", "units": ["　甲。", "　乙！"]},
            {"id": "C", "zh": "结尾", "ja": "終わり", "sentences": [" 结尾 "]},
        ]
        data = json.loads(s.review_prompt(rows).split("本次输入\n")[-1])
        self.assertEqual(
            data["sentence_map"], {"A": ["甲 乙", "丙", "丁。", [3, 4]], "C": [" 结尾 "]}
        )
        self.assertEqual(restore_connections(data), s.make_scope(rows)["joins"])
        one = json.loads(s.review_prompt(ROWS[:1]).split("本次输入\n")[-1])
        self.assertEqual(one["connections"], {})
        self.assertEqual(one["sentence_map"], {})


class CalibrationTests(unittest.TestCase):
    def test_repeated_root_and_union(self):
        issues = [found(), found(unit="P002.2", severity="M"), found("p", severity="P"),
                  found("u", severity="U"), found("b", item="B")]
        counts = s.issue_counts(issues)
        self.assertEqual(counts["A"], {"entries": 2, "roots": 1, "major_roots": 1})
        self.assertEqual(counts["R"]["entries"], 0)

    def test_shared_text_changed_class_without_changing_score(self):
        a = s.score(ROWS, review(ROWS, [found(item="A2", severity="U")]))
        b = s.score(ROWS, review(ROWS, [found(item="R2", severity="M")]))
        cases = s.review_changes(a, b, ROWS, ROWS)
        self.assertEqual(cases, [dict(unit="P002.1", quote="待って", prior=["A2/U"], current=["R2/M"])])
        self.assertEqual(a["A"], 50)
        self.assertFalse(b["eligible"])
        self.assertIn("不自动改分", s.markdown(dict(b, review_changes=cases)))

    def test_quote_length_does_not_invent_a_new_verdict(self):
        rows = deepcopy(ROWS)
        rows[1]["ja"] = "冬の朝に静かに歩きます。"
        def make(*q):
            return s.score(rows, review(rows, [found(str(i), quote=t) for i, t in enumerate(q)]))
        a = make("朝に静かに歩き")
        for b in [make("朝に静かに歩きます。"), make("に静かに歩きます")]:
            self.assertFalse(s.review_changes(a, b, rows, rows))
        self.assertEqual(len(s.review_changes(a, make("朝に静かに歩きます", "冬の朝に静かに歩き"), rows, rows)), 3)
        self.assertEqual(len(s.review_changes(make("冬の朝"), make("冬の朝に"), rows, rows)), 2)

    def test_absent_or_changed_quote_and_mismatch(self):
        a = s.score(ROWS, review(ROWS, [found()]))
        b = s.score(ROWS, review(ROWS))
        self.assertEqual(s.review_changes(a, b, ROWS, ROWS)[0]["current"], [])
        changed = deepcopy(ROWS)
        changed[1]["ja"] = "お待ちください。"
        c = s.score(changed, review(changed))
        self.assertFalse(s.review_changes(a, c, ROWS, changed))
        with self.assertRaises(ValueError):
            s.review_changes(a, c, ROWS, ROWS)
        with self.assertRaises(ValueError):
            s.review_changes(a, dict(b, scope_sha256="bad"), ROWS, ROWS)

    def test_only_scored_roots_and_raw_score_stable(self):
        result = s.score(ROWS, review(ROWS, [found(), found("F2", severity="P")]))
        self.assertEqual(result["counts"]["A"]["roots"], 1)
        self.assertEqual(result["A"], 48)
        self.assertFalse(s.review_changes(result, result, ROWS, ROWS))


if __name__ == "__main__":
    unittest.main()
