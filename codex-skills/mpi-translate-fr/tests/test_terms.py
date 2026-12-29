import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from terms import load_glossary, lookup


def sample():
    book = Workbook()
    book.remove(book.active)
    for title, line, labels, records in [
        ("学员手册术语", 5, ["中文术语", "英语参考"], [
            ("甲班", "Class A", "classe A"),
            ("乙班", "Class B", "classe B / groupe B"),
        ]),
        ("同喜班59课", 5, ["课次", "中文课名", "手册英语课名"], [
            (1, "甲班", "Class A", "Leçon A"),
        ]),
        ("MPI机构与项目", 5, ["中文术语", "英语原录"], [
            ("甲班", "Class A", "Projet A"),
        ]),
        ("佛教与定稿书目", 3, ["中文术语", "英语原录"], [
            ("甲班", "Class A", "groupe A"),
            ("丙", "first meaning", "sens un"),
            ("丙", "second meaning", "sens deux"),
            ("丁", "D", "terme D"),
            (" 丁 ", "another D", "terme D "),
        ]),
    ]:
        sheet = book.create_sheet(title)
        for col, label in enumerate([*labels, "法语定稿（Français）"], 1):
            sheet.cell(line, col, label)
        for row in records:
            sheet.append(row)
    return book


class GlossaryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "example.xlsx"
        self.book = sample()
        self.book.save(self.path)

    def test_read_only_snapshot_and_hash(self):
        before = self.path.read_bytes()
        digest = hashlib.sha256(before).hexdigest()
        g = load_glossary(self.path, expected_sha256=digest)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(g.summary()["workbook_sha256"], digest)
        self.assertEqual(g.summary()["rows"], 9)
        self.assertEqual(g.summary()["distinct_terms"], 4)
        self.assertEqual(g.summary()["multiple_french_forms"], 2)
        self.assertEqual(lookup(g, "丁")["workbook_sha256"], digest)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            load_glossary(self.path, expected_sha256="0" * 64)

    def test_specialized_sources_keep_evidence_and_conflicting_alternatives(self):
        g = load_glossary(self.path)
        for domain, expected, cell in [
            ("lesson", "Leçon A", "D6"), ("mpi", "Projet A", "C6"),
            ("handbook", "classe A", "C6"), ("dharma", "groupe A", "C4"),
        ]:
            with self.subTest(domain=domain):
                result = lookup(g, "甲班", domain, "本文此处的甲班")
                self.assertEqual(result["status"], "candidate")
                self.assertEqual(result["candidate"], expected)
                self.assertEqual(len(result["candidates"]), 4)
                first = result["candidates"][0]
                self.assertEqual((first["domain"], first["cell"]), (domain, cell))
                self.assertEqual(first["french"], expected)
                self.assertEqual(result["context"], "本文此处的甲班")

    def test_no_guessing_sense_or_fallback(self):
        g = load_glossary(self.path)
        for term, domain in [
            ("甲班", None), ("丙", "dharma"), ("乙班", "handbook"), ("丁", "mpi"),
        ]:
            with self.subTest(term=term, domain=domain):
                result = lookup(g, term, domain, "在手册中引用一个书名")
                self.assertEqual(result["status"], "human_review")
                self.assertIsNone(result["candidate"])
                self.assertTrue(result["candidates"])

    def test_identical_variants_keep_all_references(self):
        g = load_glossary(self.path)
        result = lookup(g, " 丁 ", "dharma")
        self.assertEqual(result["candidate"], "terme D")
        self.assertEqual([r["row"] for r in result["candidates"]], [7, 8])

    def test_exact_chinese_only_and_unknown_domain(self):
        g = load_glossary(self.path)
        for term in ["甲", "Class A", "classe A"]:
            result = lookup(g, term)
            self.assertEqual(result["status"], "not_found")
            self.assertFalse(result["candidates"])
        with self.assertRaises(ValueError):
            lookup(g, "甲班", "invalid")
        with self.assertRaises(ValueError):
            lookup(g, " ")

    def test_fail_on_incomplete_or_dynamic_rows_and_schema_drift(self):
        for cell, value in [("A5", "英文"), ("C6", None), ("C6", "=1+1")]:
            with self.subTest(cell=cell, value=value):
                book = sample()
                book["学员手册术语"][cell] = value
                book.save(self.path)
                with self.assertRaisesRegex(ValueError, "学员手册术语"):
                    load_glossary(self.path)
        del self.book["同喜班59课"]
        self.book.save(self.path)
        with self.assertRaisesRegex(ValueError, "同喜班59课"):
            load_glossary(self.path)

    def test_cli_separates_unresolved_choice_from_invalid_input(self):
        command = [sys.executable, "-B", SCRIPTS / "terms.py", "--workbook", self.path,
                   "--term", "丙", "--domain", "dharma", "--context", "第二种用法"]
        run = subprocess.run(command, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], "human_review")
        self.assertEqual(result["context"], "第二种用法")
        bad = subprocess.run([*command, "--sha256", "0" * 64], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("SHA-256", bad.stderr)
        self.assertFalse(bad.stdout)


if __name__ == "__main__":
    unittest.main()
