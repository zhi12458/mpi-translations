"""Round-trip checks. Real fixtures are optional and used only for local structure tests."""

import json
import os
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.table import Table

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prepare
import word_ja as word


def item(key, text, role="body", **other):
    return {"id": key, "role": role, "ja": text, "zh": text, **other}


class TestWord(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)

    def build(self, rows, status="work", **options):
        result = word.export(rows, self.folder, status, **options)
        self.assertEqual(
            result, json.loads((self.folder / "word-check.json").read_text(encoding="utf-8"))
        )
        return [Document(self.folder / name) for name in word.NAMES.values()]

    def round_trip_fixture(self, source):
        # Echoing the Chinese labels avoids a real translation or any API request.
        raw = Path(source).read_bytes()
        data, layout, _ = prepare.word_source(raw, None, {}, None)
        frozen = {"source.json": prepare.encode(data), "structure.json": prepare.encode(layout)}
        manifest = {
            "source": {"sha256": prepare.sha(raw), "units": len(data)},
            "artifacts": {k: prepare.sha(v) for k, v in frozen.items()},
        }
        prepare.write_new_files(self.folder, {**frozen, "manifest.json": prepare.encode(manifest)})
        _, selected = prepare.select_work(self.folder)
        visible = {r["id"]: r["zh"] for r in selected}
        return self.build(
            [dict(r, ja=visible.get(r["id"], ""), zh=visible.get(r["id"], "")) for r in data]
        )

    def test_long_original_can_flow_below_bilingual_heading(self):
        _, bi = self.build([item("A", "题目", "h1"), item("B", "长段" * 800), item("C", "短句")])
        self.assertEqual(
            [p.paragraph_format.keep_with_next for p in bi.paragraphs[::2]],
            [True, False, True],
        )

    def test_ruby_preserved_in_both_editions(self):
        data = [
            item(
                "P001",
                "特別な用例と用例\n第二段\t走る",
                ruby=[{"base": "用例", "reading": "ようれい"}, {"base": "走", "reading": "はし"}],
            )
        ]
        for doc in self.build(data):
            self.assertEqual(len(doc.element.xpath(".//w:ruby")), 2)
            self.assertEqual(
                word.read_text(doc.paragraphs[-1]._p),
                (data[0]["ja"], [(3, "用例", "ようれい"), (13, "走", "はし")]),
            )
            self.assertTrue(doc.sections[0].footer._element.xpath(".//w:fldSimple[@w:instr='PAGE']"))

    def test_reading_width_and_line_spacing(self):
        data = [
            item("P001", "『経典』の一節を読みます。", ruby=[{"base": "経典", "reading": "きょうてん"}])
        ]
        for doc in self.build(data):
            section = doc.sections[0]
            width = section.page_width - section.left_margin - section.right_margin
            for name in ("Normal", "Original"):
                style = doc.styles[name]
                self.assertLessEqual(width / style.font.size, 40)
                self.assertGreaterEqual(style.paragraph_format.line_spacing / style.font.size, 1.5)
            self.assertEqual(doc.paragraphs[-1]._p.xpath("./w:pPr/w:spacing/@w:lineRule"), ["atLeast"])

    def test_note_line_preserves_ruby_numbering_and_following_text(self):
        text = "本文（訳注）も本文。\n（訳注）ここでの慈とは。\n次の慈と悲。\n（訳注）補足。"
        rows = [
            item(
                "A",
                text,
                autonum="q",
                ruby=[{"base": "慈", "reading": "じ"}, {"base": "悲", "reading": "ひ"}],
            ),
            item("B", "次の問。", autonum="q"),
        ]
        for bilingual, doc in enumerate(self.build(rows)):
            p = doc.paragraphs[bilingual]._p
            self.assertEqual(word.read_text(p), (text, word.readings(rows[0])))
            self.assertEqual(len(p.xpath(".//w:br")), 3)
            self.assertEqual(
                p.xpath(f".//w:r[w:rPr/w:color[@w:val='{word.MUTED}']]/w:t/text()"),
                ["（訳注）ここでの", "じ", "慈", "とは。", "（訳注）補足。"],
            )
            self.assertEqual(p.xpath(".//w:rubyBase/w:r/w:rPr/w:color/@w:val"), [word.MUTED, word.INK])
            self.assertEqual(p.xpath(".//w:rubyBase/w:r/w:rPr/w:sz/@w:val"), ["21", "21"])
            ids = doc.element.xpath(".//w:numPr/w:numId/@w:val")
            self.assertEqual(len(ids), 2)
            self.assertEqual(ids[0], ids[1])

    def test_note_at_start_and_adjacent_notes(self):
        text = "（訳注）一。\n（訳注）二。\n\n本文。"
        for doc in self.build([item("A", text)]):
            p = doc.paragraphs[-1]
            self.assertEqual(p.text, text)
            self.assertEqual(
                [r.text for r in p.runs if str(r.font.color.rgb) == word.MUTED],
                ["（訳注）一。", "（訳注）二。"],
            )
            self.assertIsNone(p.runs[-1].font.color.rgb)

    def test_bilingual_page_break_only_before_selected_source(self):
        rows = [item("A", "本文。"), item("B", "まとめ", "h1"), item("C", "結び。\n（訳注）補足。")]
        plain, comparison = self.build(rows)
        self.assertFalse(comparison.element.xpath(".//w:pageBreakBefore"))
        ja, bi = self.build(rows, bilingual_page_breaks=["B"])
        self.assertEqual(plain.element.xml, ja.element.xml)
        self.assertEqual(
            bi.element.xpath(".//w:p[w:pPr/w:pageBreakBefore]/w:bookmarkStart/@w:name"),
            ["zh_B"],
        )
        check = json.loads((self.folder / "word-check.json").read_text())
        self.assertEqual(check["bilingual_page_breaks"], ["B"])

    def test_page_break_rejects_unknown_id_or_table_cell(self):
        rows = [item("A", "本文。"), item("T", "表", table="table", row=0, col=0)]
        for key in ("missing", "T"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                self.build(rows, bilingual_page_breaks=[key])

    def test_omitted_text_is_detected(self):
        rows = [item("P061", "前半。後半。")]
        ja, _ = self.build(rows)
        ja.paragraphs[0].runs[-1].text = "前半。"
        path = self.folder / word.NAMES[False]
        ja.save(path)
        with self.assertRaisesRegex(ValueError, "P061"):
            word.verify(path, rows, False)

    def test_invalid_data(self):
        for rows in (
            [],
            [item("A", "本文")] * 2,
            [item("A", "語", ruby=[{"base": "語", "reading": ""}])],
            [item("A", "語", ruby=[{"base": "語彙", "reading": "ごい"}])],
            [
                item(
                    "A",
                    "語彙",
                    ruby=[{"base": "語", "reading": "ご"}, {"base": "語彙", "reading": "ごい"}],
                )
            ],
            [item("A", "序文", "toc1", target="B"), item("B", "本文", "h1")],
            [item("A", "序文", "toc1", target="B"), item("B", "序文", "h2")],
            [item("A", "表", table="table", row=0, col=1)],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                word.export(rows, self.folder)

    def test_bookmarks_and_native_table(self):
        data = [item("TOC1", "第一章", "toc1", target="H1"), item("H1", "第一章", "h1")]
        data += [item(f"T{i}", str(i), table="T", row=i // 3, col=i % 3) for i in range(6)]
        for doc in self.build(data):
            self.assertEqual(len(doc.tables[0].rows), 2)
            self.assertTrue(doc.tables[0].rows[0]._tr.xpath("./w:trPr/w:tblHeader"))
            self.assertEqual(doc.tables[0].cell(1, 1).paragraphs[-1].text, "4")
            self.assertTrue(doc.element.xpath(".//w:hyperlink[@w:anchor='ja_H1']"))
            self.assertTrue(doc.element.xpath(".//w:bookmarkStart[@w:name='ja_H1']"))

    def test_numbering_restart(self):
        rows = [
            item("Q" + str(i), text, autonum=group)
            for i, (text, group) in enumerate([("問", "first"), ("次", "first"), ("再開", "second")])
        ]
        for doc in self.build(rows, "reviewed"):
            ids = doc.element.xpath(".//w:numPr/w:numId/@w:val")
            self.assertEqual(len(ids), 3)
            self.assertEqual(ids[0], ids[1])
            self.assertNotEqual(ids[1], ids[2])
            for n in set(ids):
                numbering = doc.part.numbering_part.element
                self.assertTrue(
                    numbering.xpath(f"./w:num[@w:numId='{n}']/w:lvlOverride/w:startOverride[@w:val='1']")
                )
            self.assertIn("AI", doc.sections[0].footer.paragraphs[0].text)

    @unittest.skipUnless(os.getenv("MPI_JA_BOOK_FIXTURE"), "optional Chinese book")
    def test_local_book_structure(self):
        src = Document(os.environ["MPI_JA_BOOK_FIXTURE"])
        pars = src.paragraphs
        bookmarks = {
            name: i for i, p in enumerate(pars, 1) for name in p._p.xpath(".//w:bookmarkStart/@w:name")
        }
        targets, toc = set(), []
        for i, p in enumerate(pars, 1):
            if not p.style.name.lower().startswith("toc "):
                continue
            (anchor,) = p._p.xpath(".//w:hyperlink/@w:anchor")
            dest = bookmarks[anchor]
            title = p.text.split("\t")[0]
            level = p.style.name[-1]
            self.assertEqual(pars[dest - 1].text.strip(), title.strip())
            self.assertEqual(pars[dest - 1].style.name, "Heading " + level)
            targets.add(dest)
            toc.append(level)
        self.assertEqual(len(toc), 20)
        self.assertEqual(len(targets), 20)
        self.assertEqual(set(toc), {"1", "2", "3"})
        ja, bi = self.round_trip_fixture(os.environ["MPI_JA_BOOK_FIXTURE"])
        for doc, count in [(ja, 20), (bi, 40)]:
            links = doc.element.xpath(".//w:hyperlink/@w:anchor")
            self.assertEqual(len(links), count)
            self.assertTrue(set(links).issubset(doc.element.xpath(".//w:bookmarkStart/@w:name")))

    @unittest.skipUnless(os.getenv("MPI_JA_HANDOUT_FIXTURE"), "optional Chinese handout")
    def test_local_handout_structure(self):
        src = Document(os.environ["MPI_JA_HANDOUT_FIXTURE"])
        groups = []
        for block in src.iter_inner_content():
            if isinstance(block, Table):
                continue
            text = block.text
            if re.match(r"^（[一二三四五]）", text):
                groups.append([])
            if match := re.match(r"^(\d+)．", text):
                groups[-1].append(int(match.group(1)))
        self.assertEqual(groups, [[1, 2], [1, 2], [1, 2, 3, 4], [1, 2, 3], [1, 2]])
        for doc in self.round_trip_fixture(os.environ["MPI_JA_HANDOUT_FIXTURE"]):
            items = [p.text for p in doc.paragraphs if re.match(r"^(?:（[一二三四五]）|\d+．)", p.text)]
            self.assertEqual(
                items,
                [p.text for p in src.paragraphs if re.match(r"^(?:（[一二三四五]）|\d+．)", p.text)],
            )
            (table,) = doc.tables
            self.assertEqual((len(table.rows), len(table.columns)), (5, 3))
            for y in range(5):
                for x in range(3):
                    self.assertEqual(table.cell(y, x).paragraphs[-1].text, src.tables[0].cell(y, x).text)


if __name__ == "__main__":
    unittest.main()
