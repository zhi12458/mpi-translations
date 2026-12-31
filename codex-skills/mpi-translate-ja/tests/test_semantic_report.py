"""Use synthetic records only, without side effects outside temporary directories."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import semantic_report as report


class TestSemanticReport(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dest = self.root / "out" / "test.docx"
        self.base = self.root / "semantic"
        self.base.mkdir()
        self.records = self.base / "chinese-semantic-segmentation.jsonl"
        self.reviews = self.base / "chinese-semantic-segmentation-review.jsonl"
        self.overview = self.root / "work" / "approved.json"
        self.analysis = self.root / "calls" / "deepseek-001-analysis" / "output.json"
        src = [
            dict(id="P001", zh="测试篇名", role="title"),
            dict(id="P026", zh="雨停了，他就出门。", role="body"),
        ]
        self.save(self.root / "inputs" / "source.json", src)
        raw = (src[0]["zh"] + "\n\n" + src[1]["zh"] + "\n").encode()
        digest = report.sha(raw)
        (self.base / "source.dj").write_bytes(raw)
        split = "雨停了，｜他就出门。"
        self.view = [
            dict(
                id=s["id"],
                zh=s["zh"],
                split=s["zh"] if i == 0 else split,
                english=[f"E{i + 1:03d}"],
                en_note="核对先后关系",
            )
            for i, s in enumerate(src)
        ]
        self.save(self.overview, self.view)
        self.save(
            self.analysis,
            {
                "rows": [
                    dict(id="P001", risk="structure", meaning="篇名", protect="保留原题"),
                    dict(id="P026", risk="high", meaning="下雨结束后出门", protect="先后顺序"),
                ]
            },
        )
        self.seg = []
        for i, s in enumerate(src):
            lid = f"L{2 * i + 1:03d}"
            units = [
                dict(text=t, semantic_roles={"proposition": "保留主语和指代"}, logic_relation="承接")
                for t in self.view[i]["split"].split("｜")
            ]
            self.seg.append(
                dict(
                    origin=s["id"],
                    source_text=s["zh"],
                    source_line=2 * i + 1,
                    paragraph_id=lid,
                    source_sha256=digest,
                    source_line_sha256=report.sha(s["zh"].encode()),
                    segmented_chinese=self.view[i]["split"],
                    meaning_units=units,
                    status="safe",
                    changes=[{"type": "boundary"}] if i else [],
                    protected_constraints=["先后顺序" if i else "保留原题"],
                    risk_items=[dict(interpretation="事件有先后", constraint="人物指代不变")]
                    if i
                    else [],
                )
            )
        self.save(self.records, self.seg)
        self.review = dict(
            paragraph_id="L003",
            decision="approved",
            reason="分界准确",
            source_sha256=digest,
            segmented_line_sha256=report.sha(split.encode()),
            resolved_status="safe",
            omission_count=0,
            addition_count=0,
        )
        self.save(self.reviews, [self.review])

    def save(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".jsonl":
            text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in value)
        else:
            text = json.dumps(value, ensure_ascii=False)
        path.write_text(text, encoding="utf-8")

    def test_export_reopens_printable_report_and_preserves_original(self):
        result = report.export(self.root, self.dest)
        self.assertEqual(result["paragraphs"], 2)
        self.assertEqual(result["reviewed_splits"], 1)
        self.assertEqual(result["docx_sha256"], report.sha(self.dest.read_bytes()))
        doc = Document(self.dest)
        text = "\n".join(p.text for p in doc.paragraphs)
        for value in (
            "测试篇名",
            "P026",
            "雨停了，他就出门。",
            "雨停了，｜他就出门。",
            "先后顺序",
            "保留主语和指代",
            "事件有先后",
            "人物指代不变",
            "分界准确",
            "E002",
            "核对先后关系",
        ):
            self.assertIn(value, text)
        self.assertEqual(len([p for p in doc.paragraphs if p.style.name == "Heading 1"]), 2)
        self.assertEqual(
            len(doc.sections[0].footer._element.xpath(".//w:fldSimple[@w:instr='PAGE']")), 1
        )
        with self.assertRaises(FileExistsError):
            report.export(self.root, self.dest)

    def test_revised_boundary_uses_final_split_without_false_unit_alignment(self):
        new = "雨停了，｜他｜就出门。"
        self.seg[1]["segmented_chinese"] = new
        self.view[1]["split"] = new
        self.review.update(decision="revised_approved", segmented_line_sha256=report.sha(new.encode()))
        self.save(self.reviews, [self.review])
        self.save(self.records, self.seg)
        self.save(self.overview, self.view)
        doc, _, _ = report.build(self.root)
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn(new, text)
        self.assertNotIn("命题 1", text)
        self.assertIn("调整了分界", text)

    def test_no_english_reference_is_not_a_fake_match(self):
        for item in self.view:
            item.update(english=[], en_note="")
        self.save(self.overview, self.view)
        doc, _, _ = report.build(self.root)
        self.assertNotIn("英文参考", "\n".join(p.text for p in doc.paragraphs))

    def test_incomplete_or_stale_review_does_not_generate_file(self):
        for reviews in (
            [],
            [self.review, self.review],
            [dict(self.review, omission_count=1)],
            [dict(self.review, segmented_line_sha256="0" * 64)],
            [dict(self.review, decision="rejected")],
        ):
            self.save(self.reviews, reviews)
            with self.assertRaisesRegex(ValueError, "复核"):
                report.export(self.root, self.dest)
            self.assertFalse(self.dest.exists())

    def test_changed_approved_text_or_source_is_rejected(self):
        self.save(self.overview, list(reversed(self.view)))
        with self.assertRaisesRegex(ValueError, "顺序"):
            report.build(self.root)
        self.save(self.overview, self.view)
        (self.base / "source.dj").write_text("测试篇名\n\n雨停了。\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "版本"):
            report.build(self.root)

    def test_unverified_analysis_must_not_be_presented_as_complete(self):
        receipt = self.analysis.parent / "receipt.json"
        self.save(receipt, {"status": "complete", "output_sha256": "0" * 64})
        with self.assertRaisesRegex(ValueError, "调用记录"):
            report.build(self.root)


if __name__ == "__main__":
    unittest.main()
