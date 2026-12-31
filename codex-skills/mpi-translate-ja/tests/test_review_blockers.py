"""Offline gate checks, using only synthetic review records."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import finish


class ReviewBlockersTest(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="P001", kind="等义", action="保留：次序相同", reason="先坐后走。")
        self.bilingual = [dict(id="P001", severity="preference")]
        self.rubric = [dict(unit="P001.1", item="R4", severity="P", required=False)]
        self.votes = [
            dict(source=source, index=1, action="保留：仍可读出先后", reason="「てから」明确表示先后。")
            for source in ("双语", "评分")
        ]

    def blockers(self, **resolutions):
        raw = {"gpt-compare": dict(decisions=self.votes), "gpt-score": dict(issues=self.rubric)}
        files = {
            "ds-check.json": dict(result=dict(issues=self.bilingual)),
            "differences.json": [self.row],
        }
        with (
            patch.object(finish, "get_raw", lambda p: raw[p.name]),
            patch.object(finish, "load", lambda p: files[p.name]),
        ):
            return finish.review_blockers(Path("edition"), dict(resolutions=resolutions))

    def test_retention_and_legacy_wording(self):
        self.assertEqual(self.blockers(), [])
        self.row.update(kind="回译偏差", action="保留日文。")
        for vote in self.votes:
            vote["action"] = "保留"
        self.assertEqual(self.blockers(), [])
        self.votes[1]["action"] = "采纳"
        self.assertEqual(self.blockers(), ["评分:1"])
        self.assertEqual(self.blockers(**{"评分:1": "「てから」已交代动作次序，无须另加副词。"}), [])

    def test_local_pending_overrides_earlier_retention(self):
        self.assertEqual(self.blockers(P001="待核：仍须核对次序"), ["P001"])
        self.assertEqual(self.blockers(**{"评分:1": "修改：须明确对象"}), ["评分:1"])

    def test_unclear_or_missing_verdict_is_not_retention(self):
        for action in ("待核：先后是否明确", "修改：调整次序", "修改:调整次序",
                       "建议修改", "保留：  ", " ", "保留或修改"):
            with self.subTest(action=action):
                self.votes[0]["action"] = action
                self.assertEqual(self.blockers(), ["双语:1"])
        self.votes.pop(0)
        self.assertEqual(self.blockers(**{"双语:1": "保留：次序清楚。"}), ["双语:1"])

    def test_same_reason_needs_explicit_links_and_cannot_close_a_nearby_issue(self):
        self.row.update(kind="日文歧义", action="待核：先后是否明确")
        self.bilingual[0]["severity"] = "minor"
        self.rubric[0]["severity"] = "L"
        for vote in self.votes:
            vote["action"] = "修改：明写先后"
        self.rubric.append(dict(unit="P001.2", item="R2", severity="L", required=False))
        self.votes.append(dict(source="评分", index=2, action="修改：补对象", reason="对象未交代。"))
        keys = ("P001", "双语:1", "评分:1")
        reason = "保留：原文的先后由「てから」明确表达。"
        self.assertEqual(self.blockers(P001=reason), ["双语:1", "评分:1", "评分:2"])
        self.assertEqual(self.blockers(**dict.fromkeys(keys, reason)), ["评分:2"])
        for pending in ("待核：仍需查原文", "修改：另稿处理", "保留： ", "保留", " "):
            with self.subTest(pending=pending):
                self.assertEqual(self.blockers(**dict.fromkeys(keys, pending)), [*keys, "评分:2"])

    def test_required_findings_and_contested_meaning_override_retention(self):
        self.bilingual[0]["severity"] = "uncertain"
        for kind in ("日译偏差", "待确认", "日文歧义"):
            self.row["kind"] = kind
            for severity, required, item in (("M", False, "A2"), ("S", False, "A1"),
                                             ("U", True, "A3"), ("L", True, "R1"), ("L", False, "B")):
                with self.subTest(kind=kind, severity=severity, item=item):
                    self.rubric[0].update(severity=severity, required=required, item=item)
                    self.assertEqual(self.blockers(), ["P001", "双语:1", "评分:1"])

    def test_empty_evidence_and_duplicate_votes_fail(self):
        self.votes[1]["reason"] = " "
        with self.assertRaisesRegex(ValueError, "评分:1"):
            self.blockers()
        self.votes[1] = self.votes[0]
        with self.assertRaisesRegex(ValueError, "双语:1"):
            self.blockers()
        self.votes[1] = dict(self.votes[0], index=3)
        with self.assertRaisesRegex(ValueError, "双语:3"):
            self.blockers()

    def test_local_retention_cannot_override_mandatory_root_at_finalization(self):
        rows = [dict(id="P001", zh="先坐后走。", ja="座ってから歩きます。")]
        scope = finish.scoring.make_scope(rows)
        review = dict(
            scope_sha256=scope["scope_sha256"], target_sha256=scope["target_sha256"],
            coverage=["P001"], strengths=[], accuracy_assessable=True,
            materials_complete=True, issues=self.rubric,
        )
        self.rubric[0].update(root="F1", level=2, ja_quote="座って", reason="测试依据", suggestion="复查")
        raw = {"gpt-compare": dict(decisions=self.votes), "gpt-score": review}
        with (
            TemporaryDirectory() as tmp,
            patch.object(finish, "get_raw", lambda p: raw[p.name]),
            patch.object(finish, "score_rows", return_value=rows),
            patch.object(finish, "check_reviews"),
            patch.object(finish, "check_notes"),
        ):
            root = Path(tmp)
            folder = root / "versions/v1"
            finish.save(folder / "target.json", rows)
            finish.save(folder / "ds-check.json", dict(result=dict(issues=self.bilingual)))
            finish.save(folder / "differences.json", [self.row])
            finish.save(folder / "decisions.json", dict(
                target_sha256=scope["target_sha256"], unchanged_evidence="已独立复核两处动作",
                resolutions={"评分:1": "保留：「てから」表达先后。"},
            ))
            for severity, required in (("S", False), ("M", False), ("U", True), ("P", False)):
                with self.subTest(severity=severity):
                    self.rubric[0].update(severity=severity, required=required)
                    score = finish.finalize_score(root, "v1")
                    self.assertEqual(score["required_roots"], [] if severity == "P" else ["F1"])
                    self.assertEqual(score["eligible"], severity == "P")
