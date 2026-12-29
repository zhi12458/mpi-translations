"""Synthetic cases for post-reading reconciliation. No model scores or real receipts."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import SAMPLE, assess, setup, simulate
from feedback_fr import feedback
from review_fr import bind, materials, packet, record
from source_fr import digest, read, write


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = setup(self.root)
        self.review = assess(self.job)
        self.back = [r[3] for r in SAMPLE]
        self.dirs = [self.job / "records/recheck", simulate(self.job, "back", self.back)]
        self.title = dict(position=1, excerpt="Écouter la pluie", comment="Je pense à un exercice.",
                          risk="préférence")
        self.reader = dict(understanding="Le texte invite à écouter la pluie.",
                           observations=[self.title], ratings=[{"evidence": "Le titre annonce la pluie."}])
        self.dirs.extend(simulate(self.job, k, self.reader) for k in ("general", "informed"))
        self.delta = dict(id="P005", unit="P005.2", fr_quote="ne vous pressez pas", back="别急着", why="复查祈使强度")
        self.compare = dict(coverage=self.review["coverage"], delta=[self.delta],
                            target_sha256=self.review["target_sha256"], back_sha256=digest(self.back),
                            blockers=[dict(ref="delta.1", why="是否会读成禁止出门")])
        self.title_note = dict(unit="P001.1", refs=["general.1", "informed.1"], fr_quote="Écouter la pluie",
                               action="保留", meaning="听雨", reading="练习聆听", reason="标题与本段动作一致")
        self.note = dict(unit="P005.2", refs=["delta.1", "blocker.1"], fr_quote="ne vous pressez pas",
                         meaning="不要急", reading="可能被听成不要去", action="待裁定", reason="复核否定范围")

    def run_check(self, decisions=None):
        return feedback(self.job, "v1", self.dirs, self.compare, decisions)

    def sheet(self, *notes):
        return dict(binding_sha256=self.run_check()["binding_sha256"], decisions=list(notes),
                    reader_review={"general": "摘要未读成禁止", "informed": "评分理由没有新增疑点"})

    def new_reader(self, response, session="replacement"):
        d = self.root / session
        packet(self.job, "general", d, "v1")
        write(d / "response.json", response)
        record(self.job, d, dict(mode="simulation", provider="fixture", model="none",
                                 effort="none", settings={}, session=session), "v1")
        self.dirs[2] = d

    def test_preferences_and_critical_back_issue_are_not_cleared_by_full_score(self):
        self.assertEqual(self.review["T"], 100)
        self.assertTrue(self.review["eligible"])
        self.assertEqual(set(self.run_check()["pending"]),
                         {"general.1", "informed.1", "delta.1", "blocker.1", "general.full", "informed.full"})
        for kind in ("修订", "待裁定"):
            note = dict(self.note, action=kind)
            result = self.run_check(self.sheet(note, self.title_note))
            self.assertEqual(result["pending"], [])
            self.assertEqual(result["unresolved"], [note])
            self.assertFalse(result["feedback_clear"])
        self.assertEqual(self.review, read(self.job / "v1/review.json"))

    def test_full_reader_response_and_actual_title_required(self):
        obs = dict(self.title, risk="réussite")
        self.new_reader(dict(self.reader, observations=[obs], understanding="Sortir est interdit."))
        data = self.sheet()
        del data["reader_review"]["general"]
        out = self.run_check(data)
        self.assertIn("general.full", out["pending"])
        self.assertEqual(out["readers"]["general"]["observations"][0], obs)
        self.assertEqual(out["readers"]["general"]["understanding"], "Sortir est interdit.")
        self.new_reader(dict(self.reader, observations=[]), "empty")
        with self.assertRaisesRegex(ValueError, "标题"):
            self.run_check()

    def test_blind_only_mismatch_requires_counterevidence_and_cannot_clear_reader(self):
        for kind in ("保留", "仅回译偏差"):
            note = dict(self.note, action=kind)
            with self.assertRaisesRegex(ValueError, "依据"):
                self.run_check(self.sheet(note))
            note["counterevidence"] = "独立复核确认 ne… pas 只否定 se presser"
            result = self.run_check(self.sheet(note, self.title_note))
            self.assertEqual((result["unresolved"], result["pending"]), ([], []))
            self.assertFalse(result["feedback_clear"])  # simulated
        with self.assertRaisesRegex(ValueError, "读者意见"):
            self.run_check(self.sheet(dict(self.title_note, action="仅回译偏差")))

    def test_linked_delta_and_unit_not_interchangeable(self):
        self.compare["delta"].append(dict(self.delta, unit="P005.1", fr_quote="pleut encore", back="仍在下雨"))
        for note in [dict(self.note, refs=["delta.2", "blocker.1"], fr_quote="pleut encore"),
                     dict(self.note, fr_quote="pleut encore"), dict(self.note, unit="P005.1"),
                     dict(self.note, refs=["general.1"]), dict(self.note, refs=["delta.1", "delta.1"])]:
            with self.subTest(note=note), self.assertRaises(ValueError):
                self.run_check(self.sheet(note))

    def test_source_quotes_and_full_back_coverage(self):
        for key, value in (("back_sha256", "wrong"), ("coverage", ["P005"]), ("target_sha256", "old"),
                           ("delta", [dict(self.delta, back="禁止")]), ("delta", [dict(self.delta, fr_quote="ici")]),
                           ("blockers", [{"ref": "delta.8", "why": "疑点"}])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                feedback(self.job, "v1", self.dirs, {**self.compare, key: value})
        self.new_reader(dict(self.reader, observations=[dict(self.title, position=3)]))
        with self.assertRaisesRegex(ValueError, "原句"):
            self.run_check()

    def test_different_receipt_or_comparison_invalidates_old_decisions(self):
        data = self.sheet(self.title_note)
        self.new_reader(self.reader)
        with self.assertRaisesRegex(ValueError, "证据不符"):
            self.run_check(data)
        updated = self.sheet()
        self.delta["why"] = "新的复核依据"
        with self.assertRaisesRegex(ValueError, "证据不符"):
            self.run_check(updated)
        with self.assertRaisesRegex(ValueError, "各一份"):
            feedback(self.job, "v1", self.dirs[:-1], self.compare)

    def test_watch_covers_non_focus_and_does_not_enter_blind_packets(self):
        base = read(self.job / "basis.json")
        base["term_watch"] = [{"unit": "P005.2", "term": "急着", "source": "测试词表 C9"}]
        (self.job / "basis.json").write_text(json.dumps(base), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "替换"):
            self.run_check()
        bind(self.job, "v2", read(self.root / "translation.json"))
        write(self.job / "v2/review.json", self.review)
        for role in ("general", "informed", "back"):
            visible, _ = materials(self.job, role, "v2")
            self.assertEqual(set(visible), {"texte"} if role == "back" else {"texte", "public"})
        from feedback_fr import _signals
        from review_fr import version_data
        state = version_data(self.job, "v2")
        result = _signals(state, base, dict(general=self.reader, informed=self.reader, back=self.back), self.compare)
        self.assertEqual(result["term.1"]["unit"], "P005.2")
