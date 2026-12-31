from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mpi_handout as handout


class Handouts(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "成品"
        self.out.mkdir()
        self.source = Path(tmp.name) / "學習.docx"
        d = Document()
        d.add_heading("第２課", level=1)
        p = d.add_paragraph(style="List Number")
        p.add_run("怎樣").bold = True
        p.add_run("練習？")
        d.add_paragraph()
        t = d.add_table(rows=2, cols=2)
        t.cell(0, 0).merge(t.cell(0, 1)).text = "分享"
        t.cell(1, 0).text = "例子"
        t.cell(1, 1).text = "方法\n時間"
        d.sections[0].header.paragraphs[0].text = "課程"
        foot = d.sections[0].footer.paragraphs[0]
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), "PAGE")
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = "33"
        run.append(text)
        field.append(run)
        foot._p.append(field)
        d.save(self.source)
        self.original = self.source.read_bytes()
        self.rows = handout.extract(self.source)
        self.fr = dict(zip([r["id"] for r in self.rows], [
            "Leçon 2", "Comment pratiquer ?", "Partage", "Exemple", "Méthode", "Temps", "Cours"
        ], strict=True))

    def test_paragraphs_and_cells(self):
        self.assertEqual([r["text"] for r in self.rows], [
            "第２課", "怎樣練習？", "分享", "例子", "方法", "時間", "課程"])
        self.assertIn("r2 c1", self.rows[3]["context"])
        target, pair, notes = handout.render(self.source, self.fr, self.out, "fr")
        a, b = map(Document, (target, pair))
        self.assertEqual(a.paragraphs[1].text, "Comment pratiquer ?")
        self.assertEqual(b.paragraphs[1].text, "怎樣練習？\nComment pratiquer ?")
        for d in (a, b):
            self.assertEqual(len(d.paragraphs), 3)
            self.assertEqual(d.paragraphs[0].style.name, "Heading 1")
            self.assertEqual(d.paragraphs[1].style.name, "List Number")
            self.assertEqual(d.paragraphs[2].text, "")
            self.assertEqual(len(d.tables[0].rows[0]._tr.tc_lst), 1)
            self.assertIn("Cours", d.sections[0].header.paragraphs[0].text)
        self.assertEqual(a.tables[0].cell(1, 1).text, "Méthode\nTemps")
        self.assertEqual(b.tables[0].cell(1, 1).text, "方法\n時間\nMéthode\nTemps")
        self.assertIn("例子\nExemple", b.tables[0].cell(1, 0).text)
        self.assertEqual(self.source.read_bytes(), self.original)
        with ZipFile(target) as z, ZipFile(self.source) as src:
            self.assertIn(b"33", z.read("word/footer1.xml"))
            self.assertEqual(z.read("word/numbering.xml"), src.read("word/numbering.xml"))
        self.assertNotIn("H000", notes.read_text(encoding="utf8"))

    def test_ruby_and_issue_list(self):
        ja = dict(zip(self.fr, ["第３課", "練習しましょう。", "共有", "例", "｜方法《ほうほう》", "時間", "講座"]))
        target, pair, notes = handout.render(self.source, ja, self.out, "ja")
        for path in (target, pair):
            with ZipFile(path) as z:
                root = ET.fromstring(z.read("word/document.xml"))
            self.assertEqual(root.findtext(".//w:rt/w:r/w:t", namespaces={"w": handout.W[1:-1]}), "ほうほう")
            self.assertEqual(root.findtext(".//w:rubyBase/w:r/w:t", namespaces={"w": handout.W[1:-1]}), "方法")
        issues = notes.read_text(encoding="utf8")
        self.assertIn("H0001", issues)
        self.assertIn("H0002", issues)

    def test_incomplete_or_blank(self):
        for bad in ({}, {**self.fr, "H0002": " "}, {**self.fr, "extra": "unbound"}):
            with self.assertRaises(ValueError):
                handout.render(self.source, bad, self.out, "fr")
        self.assertFalse(list(self.out.iterdir()))


if __name__ == "__main__":
    unittest.main()
