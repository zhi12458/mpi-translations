import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import choices
import official as api
from revision_check import assess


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

    def test_criterion_and_both_hashes(self):
        for ref, k in [(self.history["targets"], "second"), (self.readers, "target_sha256"),
                       (self.readers["rows"][0]["dimensions"][0], "expected")]:
            old = ref[k]
            ref[k] = "stale"
            with self.assertRaises(ValueError):
                self.assess()
            ref[k] = old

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
