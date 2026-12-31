import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import setup
from panel_fr import reconcile
from review_fr import bind, packet, record, version_data
from source_fr import read, write


class ReviewPanelTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = setup(self.root)
        self.issue = dict(root="E1", unit="P006.1", item="A1", severity="M", level=2,
                          fr_quote="frappent", reason="动词力度", suggestion="核原义", required=False)

    def round(self, version="v1", *, left=True, right=False, repeat=False, missing=False):
        coverage = version_data(self.job, version)["scope"]["paragraphs"]
        for name, flagged in (("bilingual", False), ("recheck", left), ("second", right)):
            path = self.job / version / name
            packet(self.job, "bilingual" if name == "bilingual" else "recheck", path, version)
            write(path / "response.json", dict(issues=[self.issue] if flagged else [],
                  coverage=coverage[:-1] if name == "second" and missing else coverage))
            session = version + ("recheck" if repeat and name == "second" else name)
            record(self.job, path, dict(mode="simulation", provider="fixture", model="mock",
                   effort="none", session=session, settings={}), version)

    def test_one_sided_and_unresolved(self):
        self.round()
        check = reconcile(self.job, "v1")
        self.assertEqual(check["only_left"], ["P006.1"])
        self.assertEqual(check["pending"], ["left.1"])
        item = dict(action="保留", reason="核对中法")
        d = dict(binding_sha256=check["binding_sha256"], items={"left.1": item})
        with self.assertRaises(ValueError):
            reconcile(self.job, "v1", d)
        item["counterevidence"] = "雨声的拟人修辞"
        result = reconcile(self.job, "v1", d)
        self.assertFalse(result["panel_clear"])
        self.assertEqual(result["pending"], [])
        item["action"] = "修订"
        self.assertEqual(reconcile(self.job, "v1", d)["pending"], ["left.1"])

    def test_full_audit_requires_second_paired_review(self):
        from review_fr import audit
        basis = self.job / "basis.json"
        data = read(basis)
        basis.unlink()
        write(basis, dict(data, paired_review=True))
        bind(self.job, "paired", read(self.root / "translation.json"))
        self.round("paired")
        with self.assertRaisesRegex(ValueError, "第二份 recheck"):
            audit(self.job, [self.job / "paired/recheck"], "paired", require_all=True)

    def test_no_session_reuse(self):
        self.round(repeat=True)
        with self.assertRaisesRegex(ValueError, "重用"):
            reconcile(self.job, "v1")

    def test_missing_coverage(self):
        self.round(missing=True)
        with self.assertRaisesRegex(ValueError, "覆盖"):
            reconcile(self.job, "v1")

    def test_drift_and_wrong_binding(self):
        self.round(right=True)
        first = reconcile(self.job, "v1")
        self.assertEqual(first["both"], ["P006.1"])
        bind(self.job, "v2", read(self.root / "translation.json"))
        self.round("v2", left=False)
        second = reconcile(self.job, "v2", previous="v1")
        self.assertEqual(second["unchanged_vote_changes"], {"P006.1": [2, 0]})
        with self.assertRaisesRegex(ValueError, "绑定"):
            reconcile(self.job, "v2", dict(binding_sha256=first["binding_sha256"], items={}), "v1")

    def test_reader_cannot_ignore_unsigned_panel(self):
        from demo import assess
        from review_fr import materials
        assess(self.job)
        self.round(left=False)
        with self.assertRaises(FileNotFoundError):
            materials(self.job, "general", "v1")
        check = reconcile(self.job, "v1")
        write(self.job / "v1/decisions.json", dict(binding_sha256=check["binding_sha256"], items={}))
        with self.assertRaisesRegex(ValueError, "模拟"):
            materials(self.job, "informed", "v1")

    def test_wrong_case_rejected_before_seal(self):
        from review_fr import raw_review
        with self.assertRaisesRegex(ValueError, "引文"):
            raw_review(self.job, "v1", dict(issues=[{**self.issue, "fr_quote": "FRAPPENT"}],
                       coverage=version_data(self.job, "v1")["scope"]["paragraphs"]))

    def test_invalid_previous(self):
        with self.assertRaisesRegex(ValueError, "版本名"):
            reconcile(self.job, "v1", previous="../other")

    def split(self, second="semantic", extra=False):
        basis = self.job / "basis.json"
        data = read(basis)
        basis.unlink()
        write(basis, dict(data, split_review=True))
        t = read(self.root / "translation.json")
        bind(self.job, "draft", t)
        t["groups"][5]["fr"] = t["groups"][5]["fr"].replace("frappent", "tombent sur")
        if extra:
            t["groups"][5]["fr"] += " Encore."
        bind(self.job, "candidate", t)
        coverage = version_data(self.job, "candidate")["scope"]["paragraphs"]
        for name, role in (("bilingual", "bilingual"), ("recheck", "recheck"), ("second", second)):
            path = self.job / "candidate" / name
            packet(self.job, role, path, "candidate")
            write(path / "response.json", dict(issues=[], coverage=coverage))
            record(self.job, path, dict(mode="simulation", provider="fixture", model="mock",
                   effort="none", session=name, settings={}), "candidate")

    def test_split_each_change_keeps_its_modality_evidence(self):
        from comparison_fr import polish_diff
        self.split(extra=True)
        report = reconcile(self.job, "candidate")
        notes = polish_diff(version_data(self.job, "draft"), version_data(self.job, "candidate"))
        parts = notes[0]["changes"]
        for part in parts:
            part.update(problem="措辞", gain="清楚", scope="范围待核", verdict="保留修改",
                        modality_before="原语气", modality_after="原语气")
        d = dict(binding_sha256=report["binding_sha256"], items={}, edits=notes)
        parts[-1]["verdict"] = "待核"
        self.assertEqual(reconcile(self.job, "candidate", d)["pending"], ["edit.P006"])
        parts[-1]["modality_after"] = "强调"
        with self.assertRaisesRegex(ValueError, "语气类型"):
            reconcile(self.job, "candidate", d)

    def test_split_requires_distinct_roles(self):
        self.split("recheck")
        with self.assertRaisesRegex(ValueError, "独立复审"):
            reconcile(self.job, "candidate")

    def test_split_preserves_text_changes_focus(self):
        self.split()
        a, b = [read(self.job / "candidate" / d / "input.json") for d in ("recheck", "second")]
        self.assertNotEqual(a.pop("focus_instruction"), b.pop("focus_instruction"))
        self.assertEqual(a, b)
        self.assertNotIn("focus_instruction", read(self.job / "candidate/bilingual/input.json"))

    def test_unreported_edit_and_modality(self):
        self.split()
        report = reconcile(self.job, "candidate")
        d = dict(binding_sha256=report["binding_sha256"], items={})
        with self.assertRaisesRegex(ValueError, "实际段落"):
            reconcile(self.job, "candidate", d)
        edit = dict(id="P006", zh="落在", before="frappent", after="tombent sur", problem="力度偏强",
                    scope="不增撞击", gain="保留落下", verdict="保留修改", modality_before="命令", modality_after="陈述")
        d["edits"] = [edit]
        with self.assertRaisesRegex(ValueError, "语气类型"):
            reconcile(self.job, "candidate", d)
        edit["modality_before"] = "陈述"
        self.assertEqual(reconcile(self.job, "candidate", d)["pending"], [])
        edit["verdict"] = "待核"
        self.assertEqual(reconcile(self.job, "candidate", d)["pending"], ["edit.P006"])
