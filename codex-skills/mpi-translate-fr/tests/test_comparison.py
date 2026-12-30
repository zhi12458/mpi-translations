"""Synthetic catalog, separate bilingual and reader outcomes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from comparison_fr import calibrate, pairs, polish_changes, polish_diff, reader_panel


def row(key="A01", **kwargs):
    return {"id": key, "scores": [[100, 100], [96, 94]], "eligible": [True, True],
            "bilingual": ["a", "a"], "general": ["b", "b"], "informed": ["a", "b"], **kwargs}


class ComparisonTest(unittest.TestCase):
    def test_collisions_do_not_select_winner_or_print_text(self):
        data = [
            dict(id="A01", zh="下雨。", fr="La pluie tombe sur le pré."),
            dict(id="B1", zh="晴天。", fr="La pluie tombe sur le chemin."),
            dict(id="B02", zh="安静。", fr="LA PLUIE TOMBE SUR LE PRÉ !"),
            dict(id="C03", zh="风起。", fr=""),
        ]
        result = pairs(data)
        self.assertEqual([x["reason"] for x in result["alerts"]],
                         ["缺法文", "不同中文共用法文", "同号法文近似"])
        self.assertNotIn("pluie", str(result))
        self.assertEqual(len(result["review_ids"]), 4)

    def test_repeated_and_distinct_sources(self):
        a = dict(id="X1", zh="春来。", fr="Voici le printemps.")
        self.assertEqual(pairs([a, dict(a, id="Z1")])["alerts"][0]["reason"], "疑似重复收录")
        self.assertFalse(pairs([a, dict(id="B1", zh="风起。", fr="Le vent se lève.")])["alerts"])
        with self.assertRaises(ValueError):
            pairs([a, a])

    def test_location_maps_to_owner_only(self):
        data = dict(rows=[row("X1"), row("X10"), row("X1.2")],
                    pending=["X1.2.P003.1", "X10.1"])
        out = calibrate(data)
        self.assertEqual(out["preferences"]["bilingual"], {"a": 3})
        self.assertEqual(out["preferences"]["general"], {"unknown": 2, "b": 1})
        self.assertEqual(out["preferences"]["informed"], {"unknown": 2, "split": 1})
        self.assertIn("待核位置 X1.2.P003.1", out["human_review"]["X1.2"])
        for bad in ("Z1.1", "X1.missing", "X10.", ""):
            with self.assertRaises(ValueError):
                calibrate(dict(data, pending=[bad]))

    def test_denominators_gates_and_ceiling(self):
        out = calibrate(dict(rows=[row(), row("B", scores=[[100, 100], [None, 99]]),
                                   row("C", eligible=[False, True], scores=[[100, 100]] * 2)],
                             pending=[]))
        self.assertEqual(out["individual_scores"]["a"]["perfect"], 3)
        self.assertEqual(out["paired_scores"]["a"]["perfect"], 2)
        self.assertEqual(out["paired_scores"]["b"]["mean"], 97.5)
        self.assertEqual(out["preferences"]["general"], {"b": 1, "not_compared": 2})
        self.assertIn("总分达线但未准入", out["human_review"]["C"])
        self.assertIn("同为满分仍有偏好", out["human_review"]["C"])
        self.assertIn("general 与双语偏好相反", out["human_review"]["A01"])

    def test_no_implicit_pass_or_missing_score(self):
        for change in ({"scores": [[78, 99], [100, 100]]}, {"scores": [[101, 98], [99, 99]]},
                       {"eligible": [1, 1]}, {"bilingual": ["a"]}, {"scores": [[True, 99], [89, 90]]}):
            with self.assertRaises(ValueError):
                calibrate(dict(rows=[row(**change)], pending=[]))
        out = calibrate(dict(rows=[row(scores=[[None, None]] * 2)], pending=[]))
        self.assertIsNone(out["paired_scores"]["a"]["mean"])


class RevisionTest(unittest.TestCase):
    def setUp(self):
        self.a = dict(source_sha256="s", basis_sha256="b", rows=[dict(id="P001", zh="或", fr="va")])
        self.b = {**self.a, "rows": [dict(id="P001", zh="或", fr="peut")]}
        self.note = dict(id="P001", zh="或", before="va", after="peut", gain="语气", scope="可能", verdict="保留修改")
        self.panel = [dict(session=str(i), order=list(o), scores={v: [5]*5 for v in o},
                           full=dict(a=1, b=2, c=2), body=dict(a=1, b=1, c=1))
                      for i, o in enumerate(("abc", "bca", "cab"))]

    def test_post_edit_worksheet(self):
        self.assertEqual(polish_diff(self.a, self.a), [])
        notes = polish_diff(self.a, self.b)
        self.assertEqual(notes, [{**self.note, "gain": "", "scope": "", "verdict": "待核"}])
        with self.assertRaises(ValueError):
            polish_changes(self.a, self.b, notes)
        with self.assertRaises(ValueError):
            polish_diff(self.a, {**self.b, "basis_sha256": "other"})

    def test_restored_generation_instructions(self):
        root = Path(__file__).resolve().parents[1]
        manual = (root / "references/local.md").read_text(encoding="utf-8")
        for role in ("独立初译", "对照润色和修订"):
            prompt = manual.split("**" + role + "**")[1].splitlines()[0]
            self.assertTrue(prompt.strip())
            for key in ("verdict", "modality_before", "polish-check", "复审意见"):
                self.assertNotIn(key, prompt)

    def test_changed_only(self):
        self.assertEqual(polish_changes(self.a, self.a, [])["changed"], [])
        self.assertEqual(polish_changes(self.a, self.b, [self.note])["pending"], [])
        self.note["verdict"] = "待核"
        self.assertEqual(polish_changes(self.a, self.b, [self.note])["pending"], ["P001"])

    def test_missing_and_wrong_evidence(self):
        for notes in ([], [{k: v for k, v in self.note.items() if k != "verdict"}], [self.note]*2, [{**self.note, "after": "x"}], [{**self.note, "scope": ""}]):
            with self.assertRaises(ValueError):
                polish_changes(self.a, self.b, notes)

    def test_ceiling_preserves_votes(self):
        result = reader_panel(self.panel)
        self.assertEqual(result["totals"]["a"], [25]*3)
        self.assertEqual(result["pairs"][0]["body"], {"tie": 3})
        self.assertEqual(result["pairs"][0]["full"], {"a": 3})
        self.assertEqual(len(result["review"]), 5)

    def test_bad_panel(self):
        for patch in (dict(order=list("bac")), dict(session="1"), dict(body={}),
                      dict(scores=dict.fromkeys("abc", [True]*5))):
            with self.assertRaises(ValueError):
                reader_panel([{**self.panel[0], **patch}, *self.panel[1:]])

    def test_reviewer_sensitivity(self):
        self.panel[0]["scores"]["a"][0] = 1
        self.panel[1]["scores"]["b"][0] = 3
        out = reader_panel(self.panel)
        self.assertEqual(out["pairs"][0]["leave_one_out"], [1, -2, -1])
        self.assertTrue(any("方向相反" in flag for flag in out["review"]))
