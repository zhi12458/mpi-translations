"""Only synthetic strings are used here. No model output or real manuscript."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from word_fr import export_docs, verify_docs


def fixture():
    blocks = [
        ("title", "周二的笔记", "Le carnet du mardi", "星期二的笔记本"),
        ("toc", "借阅记录", "Les emprunts", "借书情况"),
        ("heading", "借阅记录", "Les emprunts", "借书情况"),
        ("paragraph", "早上我没有去图书馆。\n下午去了。",
         "Je ne suis pas allé à la bibliothèque ce matin.\nJ’y suis allé cet après-midi.",
         "今天早上我没去图书馆。\n我今天下午去了。"),
        ("quote", "“书带来了吗？”", "«\u00a0As-tu apporté le livre\u202f?\u00a0»", "“你把书带来了吗？”"),
        ("list", "1. 归还上周的书", "1. Rendre le livre de la semaine dernière", "1. 还上星期的书"),
        ("table", "周二\t两本", "Mardi\tDeux livres", "星期二\t两本书"),
        ("note", "记录截止至周二。", "Le relevé s’arrête au mardi.", "记录到星期二为止。"),
    ]
    rows = [dict(id=f"P{i:03}", kind=k, zh=z, fr=f, back=b)
            for i, (k, z, f, b) in enumerate(blocks, 1)]
    rows[3]["id"] = "P004_P004b"
    return rows


class WordFrenchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.rows = fixture()
        self.target = "a" * 64
        self.clean = self.path / "法语清稿.docx"

    def export(self):
        export_docs(self.path, self.rows, self.target, sample=True)

    def verify(self):
        verify_docs(self.path, self.rows, self.target, sample=True)

    def test_sample_content_order_and_versions(self):
        self.export()
        self.verify()
        for name, keys in (("中法对照稿", ("id", "zh", "fr")),
                           ("独立回译稿", ("id", "back")), ("法语清稿", ("fr",))):
            doc = Document(self.path / (name + ".docx"))
            self.assertEqual([p.text for p in doc.paragraphs], [r[k] for r in self.rows for k in keys])
            self.assertEqual(doc.core_properties.identifier, self.target)
            header = doc.sections[0].header.paragraphs[0].text
            self.assertIn("Exemple fictif" if keys == ("fr",) else "模拟样例", header)
        with self.assertRaises(ValueError):
            verify_docs(self.path, self.rows, self.target)

    def test_working_copy_not_overwritten(self):
        export_docs(self.path, self.rows, self.target)
        self.assertIn("Version de travail", Document(self.clean).sections[0].header.paragraphs[0].text)
        with self.assertRaises(ValueError):
            self.export()
        verify_docs(self.path, self.rows, self.target)

    def test_short_prompts_keep_line_breaks_and_stay_together(self):
        self.rows = [dict(id="P001", kind="paragraph", zh="想一想：\n书在哪里？\n谁借的？",
                          fr="Réfléchissez\u00a0:\nOù est le livre\u202f?\nQui l’a emprunté\u202f?",
                          back="想想看。\n书在哪儿？\n是谁借走的？")]
        self.export()
        self.verify()
        for name, keys in (("中法对照稿", ("id", "zh", "fr")),
                           ("独立回译稿", ("id", "back")), ("法语清稿", ("fr",))):
            paragraphs = Document(self.path / (name + ".docx")).paragraphs
            self.assertEqual([p.text for p in paragraphs], [self.rows[0][k] for k in keys])
            for p, key in zip(paragraphs, keys):
                if key != "id":
                    self.assertEqual(len(p._p.xpath(".//w:br")), 2)
                    self.assertTrue(p.paragraph_format.keep_together)
        self.rows[0]["fr"] = self.rows[0]["fr"].replace("\n", " ")
        with self.assertRaises(ValueError):
            self.verify()

    def test_long_blocks_and_unbroken_prose_remain_free_to_flow(self):
        self.rows = [dict(id=f"P{i}", kind="paragraph", zh="读书。", fr=fr, back="阅读。")
                     for i, fr in enumerate(("Ouvrez le livre. Lisez la suite.",
                                             "Lisez.\n" + "Une page du livre. " * 60,
                                             "\n".join(["Lisez."] * 25)), 1)]
        self.export()
        self.verify()
        for p in Document(self.clean).paragraphs:
            self.assertFalse(p.paragraph_format.keep_together)
            self.assertFalse(p.paragraph_format.keep_with_next)

    def test_omitted_negation_and_missing_file(self):
        self.export()
        doc = Document(self.clean)
        doc.paragraphs[3].text = doc.paragraphs[3].text.replace("ne suis pas", "suis")
        doc.save(self.clean)
        with self.assertRaises(ValueError):
            self.verify()
        self.clean.unlink()
        with self.assertRaises(ValueError):
            self.verify()

    def test_old_back_translation_rejected_even_if_text_matches(self):
        self.export()
        old = self.path / "old"
        export_docs(old, self.rows, "b" * 64, sample=True)
        filename = "独立回译稿.docx"
        (old / filename).replace(self.path / filename)
        with self.assertRaisesRegex(ValueError, "独立回译稿"):
            self.verify()

    def test_edited_back_translation(self):
        self.export()
        self.rows[0]["back"] += "改"
        with self.assertRaisesRegex(ValueError, "独立回译稿"):
            self.verify()

    def test_comments_revisions_and_header_leak(self):
        self.export()
        original = self.clean.read_bytes()
        for case in ("comments", "revision", "header"):
            with self.subTest(case=case):
                self.clean.write_bytes(original)
                if case == "comments":
                    with ZipFile(self.clean, "a") as z:
                        z.writestr("word/comments.xml", b"<comments/>")
                else:
                    doc = Document(self.clean)
                    if case == "revision":
                        doc.paragraphs[0]._p.append(OxmlElement("w:ins"))
                    else:
                        doc.sections[0].header.add_paragraph("旧稿")
                    doc.save(self.clean)
                with self.assertRaises(ValueError):
                    self.verify()

    def test_input_errors_leave_no_exports(self):
        for key, bad in (("fr", "Une note 中文"), ("id", "P001"), ("kind", "image"), ("back", " ")):
            with self.subTest(key=key):
                self.rows = fixture()
                self.rows[1][key] = bad
                with self.assertRaises(ValueError):
                    self.export()
                self.assertFalse(list(self.path.iterdir()))


if __name__ == "__main__":
    unittest.main()
