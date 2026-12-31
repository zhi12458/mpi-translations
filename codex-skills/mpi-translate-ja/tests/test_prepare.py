"""Local-only input fixtures. Never read an external reference or call a provider."""

import argparse
import io
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prepare as prep


def archive(files):
    output = io.BytesIO()
    with ZipFile(output, "w") as package:
        for name, data in files.items():
            package.writestr(name, data)
    return output.getvalue()


def document(blocks):
    return archive(
        {
            "word/document.xml": f'<w:document xmlns:w="{prep.W[1:-1]}"><w:body>{blocks}</w:body></w:document>'
        }
    )


def p(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def workbook():
    return archive(
        {
            "xl/workbook.xml": f'<workbook xmlns:r="{prep.R[1:-1]}"><sheets>'
            '<sheet name="审定表" r:id="r1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="r1" Target="/xl/worksheets/sheet3.xml"/></Relationships>',
            "xl/sharedStrings.xml": "<sst><si><t>中文术语</t></si><si><t>日语术语</t></si><si><t>日语术语读音</t></si>"
            "<si><r><t>心</t></r><r><t>经</t></r></si></sst>",
            "xl/worksheets/sheet3.xml": '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
            '<c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3" t="inlineStr">'
            '<is><t>甲\n乙</t></is></c><c r="C3" t="inlineStr"><is><t>あ\nい</t></is></c></row>'
            '<row r="6"><c r="A6" t="inlineStr"><is><t>心</t></is></c></row>'
            '<row r="9"><c r="A9" t="s"><v>3</v></c><c r="B9"><v>丙</v></c></row>'
            "</sheetData></worksheet>",
        }
    )


class TestPrepare(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inputs = self.root / "inputs"
        self.args = argparse.Namespace(
            source=self.root / "test.docx",
            out=self.inputs,
            rules=self.root / "rule.docx",
            glossary=self.root / "term.xlsx",
            sheet=None,
            tables=None,
            select="1,3",
            roles="1=title",
            english=None,
            english_sha256=None,
            english_scope=None,
            english_select=None,
        )
        self.args.source.write_bytes(
            document(
                p("心经")
                + p("未选内容")
                + "<w:p><w:r><w:t>心</w:t><w:br/><w:t>法</w:t><w:tab/><w:t> </w:t></w:r></w:p>"
            )
        )
        self.args.rules.write_bytes(
            document(p("手册") + "<w:tbl><w:tr><w:tc>" + p("甲") + p("乙") + "</w:tc></w:tr></w:tbl>")
        )
        self.args.glossary.write_bytes(workbook())

    def load(self, name):
        return json.loads((self.inputs / name).read_bytes())

    def test_source_exact_structure_and_local_evidence(self):
        before = {path: path.read_bytes() for path in self.root.iterdir()}
        manifest = prep.prepare(self.args)
        self.assertEqual(
            self.load("source.json"),
            [
                {"id": "P001", "zh": "心经", "role": "title"},
                {"id": "P003", "zh": "心法 ", "role": "body"},
            ],
        )
        self.assertEqual((self.inputs / "source.dj").read_text(), "心经\n\n心法 \n")
        self.assertEqual(self.load("rules.json")[1], {"table": 1, "rows": [["甲\n乙"]]})
        self.assertEqual(manifest["source"]["sha256"], prep.sha(before[self.args.source]))
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data)
        for filename, expected in manifest["artifacts"].items():
            self.assertEqual(prep.sha((self.inputs / filename).read_bytes()), expected)

    def test_overlapping_duplicate_terms_variants_and_missing_cells(self):
        prep.prepare(self.args)
        matches = self.load("terms.json")
        self.assertEqual([x["row"] for x in matches], [3, 6, 9])
        self.assertEqual(matches[0], dict(row=3, zh="心经", ja="甲\n乙", reading="あ\nい", ids=["P001"]))
        self.assertEqual(matches[1], dict(row=6, zh="心", ja="", reading="", ids=["P001", "P003"]))
        self.assertEqual(matches[2]["ja"], "丙")
        with self.assertRaises(ValueError):
            prep.glossary(workbook(), "其他表")

    def test_english_hash_only(self):
        self.args.english = self.root / "reference.docx"
        # The file is intentionally not a DOCX. The hash check must never parse it.
        self.args.english.write_bytes(b"hidden reference text")
        self.args.english_sha256 = "0" * 64
        with self.assertRaisesRegex(ValueError, "范围"):
            prep.prepare(self.args)
        self.args.english_scope = "测试范围"
        with self.assertRaisesRegex(ValueError, "不符"):
            prep.prepare(self.args)
        self.args.english_sha256 = prep.sha(self.args.english.read_bytes())
        result = prep.prepare(self.args)["english"]
        self.assertEqual(result["check"], "hash_only")
        self.assertNotIn("select", result)
        for path in self.inputs.iterdir():
            self.assertNotIn(b"hidden reference text", path.read_bytes())

    def test_partial_english_scope_checks_syntax_without_opening_word(self):
        self.args.english_select = "1-4,8"
        with self.assertRaisesRegex(ValueError, "英文参考"):
            prep.prepare(self.args)
        self.args.english = self.root / "unparsed.docx"
        self.args.english.write_bytes(b"unparsed")
        self.args.english_sha256 = prep.sha(self.args.english.read_bytes())
        self.args.english_scope = "人工确认的部分段落"
        self.args.english_select = "4-1"
        with self.assertRaisesRegex(ValueError, "选段"):
            prep.prepare(self.args)
        self.args.english_select = "1-4,8"
        self.assertEqual(prep.prepare(self.args)["english"]["select"], "1-4,8")

    def test_djot_and_plain_text_keep_physical_lines(self):
        original = "# 标题\r\n\r\n  1. *甲* \r\n".encode()
        rows, layout, raw = prep.line_source(original, None, {}, True)
        self.assertEqual(raw.encode(), original)
        self.assertEqual([r["role"] for r in rows], ["h1", "body"])
        self.assertEqual(rows[1]["id"], "P003")
        self.assertEqual(len(layout), 3)
        first, _, raw = prep.line_source(original, {1}, {}, False)
        self.assertEqual(raw, "# 标题\r\n")
        self.assertEqual(first[0]["role"], "body")

    def test_invalid_selection_and_unresolved_revisions(self):
        for spec in ("0", "-1", "4-2", "1,,2"):
            with self.assertRaises(ValueError):
                prep.selection(spec)
        self.args.roles = "2=author"
        with self.assertRaisesRegex(ValueError, "未选"):
            prep.prepare(self.args)
        with self.assertRaisesRegex(ValueError, "ins"):
            prep.word_source(document("<w:ins>" + p("修订") + "</w:ins>"), None, {}, None)

    def test_native_toc_title_anchor_and_page_number(self):
        title = (
            '<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr>'
            '<w:bookmarkStart w:name="chapter"/><w:r><w:t>题名</w:t></w:r></w:p>'
        )
        toc = (
            '<w:p><w:pPr><w:pStyle w:val="TOC2"/><w:tabs><w:tab w:val="right"/></w:tabs></w:pPr>'
            '<w:hyperlink w:anchor="chapter"><w:r><w:t>题名</w:t><w:tab/><w:t>9</w:t>'
            "</w:r></w:hyperlink></w:p>"
        )
        rows, layout, _ = prep.word_source(document(toc + title), None, {}, None)
        self.assertEqual(rows[0], dict(id="P001", zh="题名", role="toc2", target="P002"))
        self.assertEqual(layout[0]["raw_text"], "题名9")
        self.assertEqual(layout[0]["raw_controls"], [{"at": 2, "kind": "tab"}])
        with self.assertRaisesRegex(ValueError, "标题"):
            prep.word_source(document(toc + title.replace("题名", "异名")), None, {}, None)

    def test_cell_selection_multiple_paragraphs_and_numbering(self):
        table = (
            "<w:tbl><w:tr><w:tc>"
            + p("第一项")
            + p("第二项")
            + "</w:tc><w:tc><w:p/></w:tc></w:tr></w:tbl>"
        )
        numbered = (
            '<w:p><w:pPr><w:numPr><w:ilvl w:val="2"/><w:numId w:val="17"/></w:numPr></w:pPr>'
            "<w:r><w:t>子题</w:t></w:r></w:p>"
        )
        self.args.source.write_bytes(document(p("组题") + table + p("未选") + numbered))
        prep.prepare(self.args)
        self.assertEqual(len(self.load("source.json")), 2)
        self.args.out = self.root / "with-table" / "inputs"
        self.args.tables = "1"
        prep.prepare(self.args)
        _, selected = prep.select_work(self.args.out)
        self.assertEqual(selected[1], {"id": "T001R001C001", "zh": "第一项\n第二项"})
        self.assertEqual(len(selected), 3)
        rows = json.loads((self.args.out / "source.json").read_bytes())
        self.assertEqual((rows[2]["row"], rows[2]["col"], rows[2]["zh"]), (0, 1, ""))
        info = json.loads((self.args.out / "structure.json").read_bytes())
        self.assertEqual((info[-1]["numId"], info[-1]["ilvl"]), ("17", "2"))

    def test_only_simple_decimal_lists_use_automatic_renumbering(self):
        namespace = prep.W[1:-1]
        body = (
            '<w:p><w:pPr><w:numPr><w:numId w:val="17"/></w:numPr></w:pPr>'
            "<w:r><w:t>编号项目</w:t></w:r></w:p>"
        )
        for kind, automatic in (("decimal", True), ("bullet", False)):
            numbering = (
                f'<w:numbering xmlns:w="{namespace}"><w:abstractNum w:abstractNumId="8">'
                f'<w:lvl w:ilvl="0"><w:numFmt w:val="{kind}"/><w:lvlText w:val="%1."/>'
                '</w:lvl></w:abstractNum><w:num w:numId="17"><w:abstractNumId w:val="8"/>'
                "</w:num></w:numbering>"
            )
            data = archive(
                {
                    "word/document.xml": f'<w:document xmlns:w="{namespace}"><w:body>{body}</w:body></w:document>',
                    "word/numbering.xml": numbering,
                }
            )
            rows, structure, _ = prep.word_source(data, None, {}, None)
            self.assertEqual(structure[0]["numId"], "17")
            self.assertEqual("autonum" in rows[0], automatic)

    def test_work_payload_is_minimal_and_limits_require_authorization(self):
        prep.prepare(self.args)
        expected = prep.prepare_work(self.root)
        self.assertEqual(prep.task_mode(self.root), "standard")
        with self.assertRaisesRegex(ValueError, "登记模式"):
            prep.prepare_work(self.root, mode="research")
        selected = self.root / "work/selection.json"
        self.assertEqual(
            json.loads(selected.read_bytes()),
            [{"id": "P001", "zh": "心经"}, {"id": "P003", "zh": "心\n法\t "}],
        )
        auth = self.root / "authorization.json"
        self.assertFalse(auth.exists())
        for invalid in [{"deepseek": 1}, {"scope": "选段", "thread": "id", "deepseek": 1, "sakana": -1}]:
            with self.assertRaises(ValueError):
                prep.prepare_work(self.root, **invalid)
        self.assertFalse(auth.exists())
        kw = dict(scope="选段", thread="id", plan="test", deepseek=1, sakana=0)
        prep.prepare_work(self.root, **kw)
        self.assertEqual(json.loads(auth.read_bytes())["selection_sha256"], expected["selection_sha256"])
        mtime = auth.stat().st_mtime_ns
        prep.prepare_work(self.root, **kw)
        with self.assertRaisesRegex(ValueError, "保留已有文件"):
            prep.prepare_work(self.root, **{**kw, "sakana": 2})
        self.assertEqual(auth.stat().st_mtime_ns, mtime)

    def test_work_rejects_modified_inputs(self):
        prep.prepare(self.args)
        (self.inputs / "structure.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "清单不符"):
            prep.prepare_work(self.root)
        self.assertFalse((self.root / "work/selection.json").exists())


if __name__ == "__main__":
    unittest.main()
