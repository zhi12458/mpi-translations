"""Local evidence for named course titles and wording reused across editions."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import term_check


class TitleChecks(unittest.TestCase):
    def test_course_unit_and_references_have_separate_evidence(self):
        rows = [
            dict(id="P1", role="subtitle", zh="《观心篇》"),
            dict(id="P2", role="title", zh="第３４课 观心的次第"),
            dict(id="P3", role="body", zh="读《观心的次第》和《行愿》。"),
            dict(id="P4", role="h1", zh="【想一想】"),
            dict(id="P5", role="h2", zh="第一單元：學習方法"),
            dict(id="P6", role="body", zh="第34课里已经读过。"),
        ]
        terms = [
            dict(row=5, zh="观心", ja="観心", ids=["P1", "P2", "P3"]),
            dict(row=7, zh="观心的次第", ja="観心の次第", ids=["P2", "P3"]),
            dict(row=8, zh="學習方法", ja="  ", ids=["P5"]),
        ]
        self.assertEqual(term_check.title_checks(rows, terms), [
            dict(id="P1", zh="观心篇", status="仅局部命中", rows=[5], ja=[]),
            dict(id="P2", zh="观心的次第", status="整题命中", rows=[7], ja=["観心の次第"]),
            dict(id="P3", zh="观心的次第", status="整题命中", rows=[7], ja=["観心の次第"]),
            dict(id="P3", zh="行愿", status="整题未命中", rows=[], ja=[]),
            dict(id="P5", zh="學習方法", status="整题译名空缺", rows=[8], ja=[]),
        ])

    def test_embedded_title_does_not_certify_a_longer_title(self):
        for role in ("title", "subtitle", "h1"):
            src = [dict(id="P1", role=role, zh="《觀心》的修行")]
            terms = [dict(zh="觀心", ja="観心")]
            self.assertEqual(term_check.title_checks(src, terms), [
                dict(id="P1", zh="《觀心》的修行", status="仅局部命中", rows=[], ja=[])
            ])
            terms.append(dict(zh="《觀心》的修行", ja="案甲\n案乙"))
            self.assertEqual(term_check.title_checks(src, terms)[0]["ja"], ["案甲", "案乙"])

    def test_missing_named_title_is_informational(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inputs").mkdir()
            (root / "inputs/terms.json").write_text("[]")
            folder = root / "versions/v1"
            folder.mkdir(parents=True)
            rows = [dict(id="P1", zh="《观心篇》", ja="『観心篇』", role="subtitle")]
            (folder / "target.json").write_text(json.dumps(rows))
            report, errors = term_check.report([(root, "v1")])
            self.assertEqual(errors, 0)
            self.assertIn("P1 | 观心篇 | 整题未命中 | — | —", report)


class RevisionNotes(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "inputs").mkdir()
        (self.root / "inputs/terms.json").write_text("[]")
        self.scores = {}
        for v, previous, quote, text in (
            ("v1", None, "先の案", "先の案"),
            ("v2", "v1", "自分の心を振り返って", "自分の心を振り返って"),
            ("v3", "v2", "先の案", "先の案"),
        ):
            folder = self.root / "versions" / v
            folder.mkdir(parents=True)
            (folder / "score.json").write_text("{}")
            rows = [
                dict(id="P1", zh="反观自心", ja=text),
                dict(id="P2", zh="再反观一次", ja="自分の心を振り返る"),
                dict(id="P3", zh="其他内容", ja="自分の心を振り返る"),
            ]
            (folder / "target.json").write_text(json.dumps(rows))
            issue = dict(root=v + "-a", paragraphs=["P1"], zh="反观自心", ja_quote=quote,
                         suggestion="可改为「自分の心を振り返って」")
            self.scores[v] = dict(previous_version=previous, target_sha256=v, scope_sha256="scope",
                                  previous_sha256=previous, issues=[issue])

    def report(self):
        with patch("workflow.checked_score",
                   side_effect=lambda root, v, rows, **kwargs: self.scores[v]):
            text, errors = term_check.report([(self.root, "v3")], previous="v2")
        self.assertEqual(errors, 0)
        return text

    def test_reused_suggestion_reverted_body_and_other_paragraph(self):
        text = self.report()
        self.assertIn("v3 v3-a 建议中重现 v2 v2-a", text)
        self.assertIn("P1 已改，P2 仍有“自分の心を振り返”", text)
        self.assertNotIn("P3 仍有", text)
        self.assertIn("正文重新出现 v1 v1-a", text)
        self.scores["v2"]["previous_sha256"] = "unbound"
        text = self.report()
        self.assertNotIn("正文重新出现", text)
        self.assertIn("证据未能核实", text)

    def test_before_review_and_stale_evidence_remain_nonblocking(self):
        del self.scores["v3"]
        text = self.report()
        self.assertIn("跳过建议文字复查", text)
        self.assertIn("正文重新出现", text)
        (self.root / "versions/v3/score.json").unlink()
        text = self.report()
        self.assertNotIn("建议中重现", text)
        self.assertIn("正文重新出现", text)
        self.assertIn("请联查义项", text)
        text, errors = term_check.report([(self.root, "v3")], previous="v2")
        self.assertEqual(errors, 0)
        self.assertIn("证据未能核实", text)
        self.assertNotIn("正文重新出现", text)


if __name__ == "__main__":
    unittest.main()
