"""Exercise term and ruby checks on synthetic, local chapter files."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import term_check


def term(number, zh, ja, rt, *ids):
    return dict(row=number, zh=zh, ja=ja, reading=rt, ids=list(ids or ("P001",)))


def para(number, text, *marks):
    return dict(id=f"P{number:03d}", ja=text, ruby=[dict(base=base, reading=rt) for base, rt in marks])


class TestTermCheck(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def chapter(self, terms, rows, name="chapter"):
        root = self.home / name
        for path, payload in (
            (root / "inputs/terms.json", terms),
            (root / "versions/v1/target.json", rows),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload), encoding="utf-8")
        return root, "v1"

    def test_reading_positions_repeat_and_synonym_are_informational(self):
        chapter = self.chapter(
            [term(8, "修习", "修習", "しゅじゅう", "P001", "P002", "P003")],
            [para(1, "修習"), para(2, "修習と修習", ("修習", "しゅじゅう")), para(3, "別の表現")],
        )
        text, errors = term_check.report([chapter])
        self.assertEqual(errors, 0)
        self.assertIn("首现于 P001，标注于 P002", text)
        self.assertIn("P001、P002×2", text)
        self.assertIn("修習　P001、P002 | P003", text)

    def test_approved_pairs_and_ambiguous_readings(self):
        chapter = self.chapter(
            [term(5, "候选", "甲\n乙", "こう\nおつ"), term(8, "候选二", "乙", "きのと")],
            [para(1, "乙", ("乙", "おつ"))],
        )
        text, errors = term_check.report([chapter])
        self.assertEqual(errors, 0)
        self.assertIn("多项候选", text)
        self.assertIn("多个读音", text)
        self.assertIn("乙 | 5、8", text)

    def test_missing_or_unpaired_readings_and_partial_compounds_stay_pending(self):
        chapter = self.chapter(
            [
                term(3, "长词", "甲乙", "こうおつ"),
                term(5, "多选", "甲\n丙", "こう"),
                term(6, "空缺", "", ""),
            ],
            [para(1, "甲乙", ("甲", "別"))],
        )
        text, errors = term_check.report([chapter])
        self.assertEqual(errors, 0)
        self.assertIn("并非整词注音", text)
        self.assertIn("读音待核", text)
        self.assertIn("译名空缺", text)
        self.assertNotIn("甲（こう）", text)

    def test_overlapping_invalid_and_mismatched_annotations(self):
        chapter = self.chapter(
            [term(1, "长词", "甲乙", "こうおつ"), term(2, "短词", "乙", "おつ")],
            [para(1, "甲乙", ("甲乙", "こうおつ"), ("乙", "别"), ("丙", "へい"))],
        )
        text, errors = term_check.report([chapter])
        self.assertEqual(errors, 3)
        self.assertIn("重叠", text)
        self.assertIn("第2行 おつ", text)
        self.assertIn("原词不在本段", text)

    def test_first_word_inside_later_compound_is_not_mislabelled(self):
        chapter = self.chapter(
            [term(1, "长词", "甲乙", "こうおつ"), term(2, "短词", "乙", "おつ")],
            [para(1, "乙と甲乙", ("乙", "おつ"))],
        )
        text, errors = term_check.report([chapter])
        self.assertEqual(errors, 0)
        self.assertNotIn("并非整词", text)

    def test_cross_chapter_variants_and_repeated_ruby(self):
        terms = [term(3, "用词", "甲\n乙", "こう\nおつ"), term(5, "共通", "丙", "へい")]
        a = self.chapter(terms, [para(1, "甲丙", ("丙", "へい"))], "one")
        b = self.chapter(terms, [para(1, "乙丙", ("丙", "へい"))], "two")
        text, errors = term_check.report([a, b])
        self.assertEqual(errors, 0)
        self.assertIn("跨章译名变体“用词”　第1章 甲，第2章 乙", text)
        self.assertIn("跨章重复注音“丙”", text)
        self.assertEqual(text.count("译稿文件 SHA-256"), 2)

    def test_missing_source_anchor_stops_report(self):
        a = self.chapter([term(3, "用词", "甲", "こう", "P009")], [para(1, "甲")])
        with self.assertRaisesRegex(ValueError, "段号"):
            term_check.report([a])

    def test_cli_writes_findings_but_does_not_overwrite(self):
        root, version = self.chapter([term(2, "乙", "乙", "おつ")], [para(1, "乙", ("乙", "こう"))])
        out = self.home / "report.md"
        argv = [sys.executable, "-B", term_check.__file__, str(root), version, "--out", str(out)]
        self.assertEqual(subprocess.run(argv, capture_output=True).returncode, 1)
        self.assertIn("读音与审定表不符", out.read_text(encoding="utf-8"))
        self.assertEqual(subprocess.run(argv, capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
