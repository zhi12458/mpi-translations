"""Synthetic bilingual findings. The scripts verify evidence, not Buddhist doctrine."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import simulate
from review_fr import audit, bind, materials, packet, record, version_data
from scoring import score
from source_fr import analysis_units, digest, freeze, frozen, index, read, write


class PassageChecks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.job = root / "work"
        f = root / "test.txt"
        # A quote embedded in prose and a separate authorial comment.
        zh = ["论中说：“诸法无我。”", "此处以镜为喻。"]
        f.write_text("".join(zh))
        self.source = freeze(f, index(f), self.job)
        self.notes = dict(source_sha256=self.source, units=[
            dict(id=f"P001.{n}", zh=t, subject="诸法" if n == 1 else "作者",
                 negation="无我" if n == 1 else "无", degree="无", condition="无", logic="解释",
                 focus=dict(kind="论典" if n == 1 else "法义", voice="论中引语" if n == 1 else "作者",
                            source="测试用节引，非真实文献", reading="核对否定所指" if n == 1 else "保留喻体"))
            for n, t in enumerate(zh, 1)])
        write(self.job / "analysis.json", self.notes)
        write(self.job / "basis.json", dict(audience="成人", terms=[]))
        self.fr = "Le traité dit : « Les phénomènes sont sans soi. » Le miroir sert ici d’image."
        self.ok = [dict(unit="P001.1", fr_quote="sans soi", verdict="相符",
                        zh_to_fr="诸法为主语，谓语无我", fr_to_zh="只否定我"),
                   dict(unit="P001.2", fr_quote="Le miroir", verdict="相符",
                        zh_to_fr="保留镜喻", fr_to_zh="引号外为作者评论")]
        self.good = self.bind_data("good", self.fr)

    def bind_data(self, version, text):
        bind(self.job, version, dict(analysis_sha256=digest(self.notes),
             groups=[dict(ids=["P001.1", "P001.2"], fr=text)]))
        state = version_data(self.job, version)
        return dict(rows=state["rows"], scope_sha256=state["scope"]["scope_sha256"],
                    target_sha256=state["scope"]["target_sha256"], checks=self.ok, issues=[],
                    coverage=["P001"], accuracy_assessable=True, materials_complete=True)

    def test_marked_scope_bound_without_leaking_to_blind_roles(self):
        for role in ("source_check", "draft"):
            self.assertEqual(materials(self.job, role)[0]["units"][0]["focus"]["voice"], "论中引语")
        for role in ("bilingual", "recheck"):
            visible, _ = materials(self.job, role, "good")
            self.assertEqual(set(visible["rows"][0]["focus"]), {"P001.1", "P001.2"})
            simulate(self.job, role, {"checks": self.ok, "issues": []}, version="good")
        initial = score(self.good)
        report = score(dict(self.good, previous=initial))
        self.assertTrue(report["eligible"])
        write(self.job / "good/review.json", report)
        for role in ("back", "general", "informed"):
            visible, _ = materials(self.job, role, "good")
            self.assertEqual(set(visible), {"texte"} if role == "back" else {"texte", "public"})
            self.assertEqual(visible["texte"], [self.fr])
        self.good["rows"][0]["focus"].pop("P001.1")
        with self.assertRaisesRegex(ValueError, "范围|版本"):
            score(self.good)

    def test_break_before_commentary_preserves_units_but_changes_reviewed_text(self):
        # Only the pause between the quotation and the author's explanation changes.
        original = score(self.good)
        old_review = simulate(self.job, "bilingual", {"checks": self.ok, "issues": []}, version="good")
        old_back = simulate(self.job, "back", ["论中说：“诸法无我。”这里以镜为喻。"], version="good")
        text = self.fr.replace("» Le miroir", "»\nLe miroir")
        revised = self.bind_data("pause", text)
        self.assertEqual(revised["scope_sha256"], original["scope_sha256"])
        self.assertNotEqual(revised["target_sha256"], original["target_sha256"])
        for directory in (old_review, old_back):
            with self.assertRaisesRegex(ValueError, "版本"):
                audit(self.job, [directory], "pause")

        row, = materials(self.job, "recheck", "pause")[0]["rows"]
        self.assertEqual(row["fr"], text)
        self.assertEqual(set(row["focus"]), {"P001.1", "P001.2"})
        with self.assertRaisesRegex(ValueError, "专项核对"):
            score(dict(revised, previous=original, checks=self.ok[:1]))
        report = score(dict(revised, previous=original))
        write(self.job / "pause/review.json", report)
        for role in ("back", "general", "informed"):
            self.assertEqual(materials(self.job, role, "pause")[0]["texte"], [text])

    def test_missing_evidence_fails_at_receipt_and_score(self):
        for role in ("bilingual", "recheck"):
            d = self.job / "records" / role
            packet(self.job, role, d, "good")
            write(d / "response.json", {"coverage": ["P001"], "issues": []})
            with self.assertRaisesRegex(ValueError, "专项核对"):
                record(self.job, d, {}, "good")
        for checks in ([], self.ok[:1], self.ok * 2, [self.ok[0], dict(self.ok[1], unit="P001.3")],
                       [self.ok[0], dict(self.ok[1], fr_to_zh=" ")],
                       [dict(self.ok[0], fr_quote="无我"), self.ok[1]]):
            with self.subTest(checks=checks), self.assertRaises(ValueError):
                score(dict(self.good, checks=checks, previous=score(self.good)))

    def test_recovered_back_translation_does_not_clear_added_claim(self):
        extra = "et les phénomènes n’existent pas"
        data = self.bind_data("extra", self.fr.replace("sans soi.", "sans soi " + extra + "."))
        # Even a faithful-looking blind back cannot clear a located French addition.
        simulate(self.job, "back", ["".join(u["zh"] for u in self.notes["units"])], version="extra")
        issue = dict(root="D1", unit="P001.1", item="A2", severity="M", level=2,
                     fr_quote=extra, reason="额外否定诸法存在", suggestion="删除第二个判断", required=True)
        item = dict(self.ok[0], fr_quote=extra, fr_to_zh="第二判断无依据", verdict="增义", root="D1")
        data.update(issues=[issue], checks=[item, self.ok[1]])
        first = score(data)
        self.assertFalse(score(dict(data, previous=first))["eligible"])
        self.assertFalse(score(dict(self.good, previous=first))["eligible"])
        fixed = score(dict(self.good, previous=first, resolved=[dict(root="D1", evidence="复核已去除第二判断")]))
        self.assertTrue(fixed["eligible"])
        self.assertEqual(fixed["checks"], self.ok)
        with self.assertRaisesRegex(ValueError, "法文证据"):
            score(dict(self.good, checks=data["checks"], issues=[issue | {"fr_quote": "sans soi"}]))
        for issues in ([], [dict(issue, unit="P001.2")], [dict(issue, item="R1")],
                       [dict(issue, severity="L", required=False)], [dict(issue, root="D2")]):
            with self.subTest(issues=issues), self.assertRaisesRegex(ValueError, "必改"):
                score(dict(data, issues=issues))
        with self.assertRaisesRegex(ValueError, "矛盾"):
            score(dict(data, checks=self.ok))

    def test_omission_and_unresolved_reading(self):
        data = self.bind_data("missing", self.fr.split(" Le miroir")[0])
        for item, severity, verdict, quote in [("A4", "M", "漏义", ""), ("A2", "U", "待核", "sans soi")]:
            unit = "P001.2" if not quote else "P001.1"
            problem = dict(root="D", unit=unit, item=item, severity=severity, level=3,
                           fr_quote=quote, reason="镜喻未译" if not quote else "否定范围待核",
                           suggestion="重查原文", required=True)
            record_data = dict(data if not quote else self.good, issues=[problem], checks=[
                dict(c, verdict=verdict, root="D", fr_quote=quote, zh_to_fr=problem["reason"],
                     fr_to_zh="无对应原词" if not quote else "须查上下文") if c["unit"] == unit else c
                for c in self.ok])
            r = score(dict(record_data, previous=score(self.good)))
            self.assertFalse(r["eligible"])
            self.assertEqual(r["required_roots"], ["D"])
            if severity == "U":
                self.assertTrue(r["provisional"])
                self.assertEqual(r["T"], 100)

    def test_ambiguous_mark_rejected_before_translation(self):
        self.notes["units"][0]["focus"]["voice"] = ""
        with self.assertRaisesRegex(ValueError, "归属"):
            analysis_units(frozen(self.job), self.notes)
