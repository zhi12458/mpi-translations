import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import choices
import official as api
from revision_check import assess, check_plan, meets_requirements


class Revision(unittest.TestCase):
    def setUp(self):
        self.goals = dict(baseline="first", min_accuracy=50, reading_target=48,
                          checks={"P1": {"who": "scope"}})
        row = dict(A=50, R=48, T=98, provisional=False)
        self.history = dict(targets={"first": "old", "second": "text"},
                            historical={"first": dict(row), "second": dict(row)},
                            paired={"first": dict(row), "second": dict(row)})
        self.readers = dict(target_sha256="rows", passed=True, major=[], rows=[
            dict(id="P1", dimensions=[dict(name="who", expected="scope")], passed=True)])

    def assess(self):
        return assess(self.goals, "second", self.history, self.readers,
                      score_hash="text", rows_hash="rows")

    def test_uncertainty_coverage_is_separate_from_points(self):
        from revision_check import check_findings, pending_units
        issue = dict(unit="P1.2", item="A2", severity="U", root="a", reason="reading")
        reports = {"a": dict(issues=[issue, dict(issue, severity="P")]),
                   "b": dict(issues=[dict(issue, reason="range")])}
        queue = pending_units(reports)
        self.assertEqual(queue, {"P1.2/A2": "a a reading\nb a range"})
        with self.assertRaisesRegex(ValueError, "Missing registered"):
            check_findings(dict(adjudicator="X", cases=[]), "b", queue)
        self.assertFalse(meets_requirements(dict(accuracy_met=True, focus_met=True,
                                                 uncertainties_clear=False)))

    def test_accuracy_and_focus_independent(self):
        self.assertTrue(self.assess()["accuracy_met"])
        self.history["paired"]["second"]["A"] = 49
        result = self.assess()
        self.assertFalse(result["accuracy_met"])
        self.assertTrue(result["focus_met"])
        self.history["paired"]["second"]["A"] = 50
        self.readers["rows"][0]["passed"] = False
        result = self.assess()
        self.assertTrue(result["accuracy_met"])
        self.assertFalse(result["focus_met"])

    def test_plan_binds_the_unscored_questions_too(self):
        self.readers["rows"][0]["question"] = "どう読みましたか。"
        qs = [{"id": "P1", "question": "どう読みましたか。"}]
        plan = dict(source=api.sha(api.encode([])), questions=api.sha(api.encode(qs)),
                    all_criteria=self.goals["checks"])
        check_plan(plan, [], self.readers)
        for changed in (dict(source="bad"), dict(questions="bad"), dict(all_criteria={}),
                        dict(all_criteria={"P1": {"who": "different"}})):
            with self.assertRaises(ValueError):
                check_plan(dict(plan, **changed), [], self.readers)
        result = dict(self.assess(), all_reading_checks_met=False)
        self.assertTrue(meets_requirements(result))
        self.assertFalse(meets_requirements(dict(result, reading_plan_sha256="registered")))

    def test_criterion_and_both_hashes(self):
        for ref, k in [(self.history["targets"], "second"), (self.readers, "target_sha256"),
                       (self.readers["rows"][0]["dimensions"][0], "expected")]:
            old = ref[k]
            ref[k] = "stale"
            with self.assertRaises(ValueError):
                self.assess()
            ref[k] = old

    def test_registered_findings_must_be_reviewed_and_clear(self):
        self.goals["findings"] = {"P1.2/A2": "Does the metaphor change?"}
        self.history.update(adjudicator="independent", cases=[])
        with self.assertRaisesRegex(ValueError, "Missing registered"):
            self.assess()
        case = dict(key="K1", unit="P1.2", item="A2", versions={"second": ["U", "語"]})
        self.history["cases"].append(case)
        self.assertFalse(meets_requirements(self.assess()))
        case["versions"]["second"][0] = "-"
        self.assertTrue(meets_requirements(self.assess()))
        self.assertFalse(meets_requirements(dict(self.assess(), reader_review_passed=False)))
        self.history["cases"].append(dict(case, key="K2", versions={"second": ["L", "語"]}))
        self.assertFalse(meets_requirements(self.assess()))

    def test_extra_questions_and_older_risks_do_not_offset_formal_failures(self):
        result = self.assess()
        self.assertTrue(meets_requirements(result))
        self.assertFalse(meets_requirements(dict(result, scenarios_met=False)))
        self.assertFalse(meets_requirements(dict(result, risks_met=False)))
        self.assertFalse(meets_requirements(dict(result, focus_met=False, scenarios_met=True)))

    def test_supplementary_manifest_and_replay(self):
        from revision_check import check_scenarios
        from reader_outcomes import READERS
        from scenarios import evaluate
        plan = dict(baseline="first", sessions=dict(given=dict(paragraphs=["P1"], items=[
            dict(id="apply", question="どうしますか。", criteria={"action":"act"}, anchors=["P1.1"])])))
        goals = dict(baseline="first", scenario_sha256=api.sha(api.encode(plan)))
        answers = {"apply": {r: "手伝います。" for r in READERS}}
        judgments = {"apply": {"action": {
            r: dict(status="resolved", quote="手伝い", reason="行動") for r in READERS}}}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "second"
            api.save(folder / "scenario-plan.json", plan)
            for name in ("first", "second"):
                work = folder / "scenarios" / name
                rows = [{"id": "P1", "ja": name}]
                api.save(folder.parent / name / "target.json", rows)
                result = evaluate(plan, answers, judgments, target_sha256=api.sha(api.encode(rows)))
                for k, v in (("answers", answers), ("judgments", judgments), ("result", result)):
                    api.save(work / (k + ".json"), v)
            self.assertTrue(check_scenarios(folder, goals, {})["scenarios_met"])
            with self.assertRaisesRegex(ValueError, "plan or baseline"):
                check_scenarios(folder, dict(goals, scenario_sha256="different"), {})
            api.save(folder.parent / "first" / "target.json", [])
            with self.assertRaisesRegex(ValueError, "evidence changed"):
                check_scenarios(folder, goals, {})

    def test_shared_budget_across_two_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            auth = dict(limits={"deepseek": 1, "sakana": 1})
            api.save(root / "authorization.json", auth)
            folder = root / "revision-grants" / "rev"
            grant = dict(approval="test", limits={"deepseek": 2, "sakana": 1},
                         base_sha256=api.sha(api.encode(auth)))
            api.save(folder / "grant.json", grant)
            for n in "12":
                api.save(folder / f"requests-{n}.json", dict(grant_sha256=api.sha(api.encode(grant)),
                         target_sha256=n, requests=dict(back=n, bilingual=n+"b", general=n+"g")))
            with self.assertRaises(RuntimeError):
                api.reserve(root, "deepseek", "bilingual", "1")
            path, _ = api.reserve(root, "deepseek", "back", "1")
            receipt = path / "receipt.json"
            api.save(receipt, dict(api.load(receipt), status="failed"))
            api.reserve(root, "deepseek", "back", "2")
            with self.assertRaises(RuntimeError):
                api.reserve(root, "deepseek", "back", "1", retry=True)
            api.reserve(root, "sakana", "general", "1g")
            with self.assertRaises(RuntimeError):
                api.reserve(root, "sakana", "general", "2g")

    def test_context_uses_only_frozen_rows(self):
        rows = [dict(id="P1", zh="先做", ja="先に"), dict(id="P2", zh="再看", ja="見て")]
        case = dict(id="P2", anchor="見て", choices={"base":"見て", "other":"見てね"},
                    protect="test", context=["P1"])
        data, _ = choices.prepare(rows, [case], [], "seed")
        self.assertEqual(data["tasks"][0]["context"], rows[:1])
        for bad in (["P1","P1"], ["P2"], ["missing"]):
            with self.assertRaises(ValueError):
                choices.prepare(rows, [dict(case, context=bad)], [], "seed")
