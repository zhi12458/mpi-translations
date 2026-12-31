"""Exercise term and ruby checks on synthetic, local chapter files."""

import hashlib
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

    def freeze_glossary(self, root, terms):
        path = root / "inputs/glossary.json"
        path.write_text(json.dumps(terms), encoding="utf-8")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        (root / "inputs/manifest.json").write_text(
            json.dumps({"artifacts": {"glossary.json": digest}}), encoding="utf-8"
        )
        return digest

    def test_frozen_glossary_for_new_japanese_ruby_only(self):
        chapter = self.chapter([], [para(69, "随喜の心", ("随喜の心", "ずいきのこころ"))])
        legacy, errors = term_check.report([chapter])
        self.assertEqual(errors, 0)
        self.assertIn("缺少该整词", legacy)
        root, version = chapter
        digest = self.freeze_glossary(root, [
            term(61, "随喜心", "随喜の心", "ずいきのこころ"),
            term(99, "其他词", "心", "こころ"),
        ])
        out = self.home / "glossary.md"
        argv = [sys.executable, "-B", term_check.__file__, str(root), version, "--out", str(out)]
        self.assertEqual(subprocess.run(argv, capture_output=True).returncode, 0)
        text = out.read_text(encoding="utf-8")
        self.assertIn("随喜の心 | 61 | P069", text)
        self.assertIn("第61行", text)
        self.assertIn("按字面命中术语表 0 行", text)
        self.assertIn(digest, text)
        self.assertNotIn("缺少该整词", text)
        self.assertNotIn("其他词", text)
        self.assertNotIn("| 心 |", text)
        (root / "inputs/glossary.json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "glossary.json"):
            term_check.report([chapter])

    def test_frozen_glossary_keeps_ambiguous_or_missing_readings_and_catches_errors(self):
        chapter = self.chapter([], [para(1, "乙丙丁戊", ("乙", "おつ"), ("丙", "へい"),
                                         ("丁", "てい"), ("戊", "ぼ"))])
        self.freeze_glossary(chapter[0], [
            term(5, "候选", "甲\n乙", "こう\nおつ"),
            term(8, "候选二", "乙", "きのと"),
            term(10, "错音", "丙", "べい"),
            term(11, "未配对", "乙丙\n丁", "てい"),
            term(12, "长词", "戊己", "ぼき"),
        ])
        text, errors = term_check.report([chapter])
        self.assertEqual(errors, 1)
        self.assertIn("多个读音", text)
        self.assertIn("乙 | 5、8", text)
        self.assertIn("第10行 べい", text)
        self.assertEqual(text.count("缺少该整词"), 2)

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

    def test_previous_uses_same_paragraph_all_alternatives_and_body_only(self):
        terms = [term(7, "原词", "甲\n乙", "こう\nおつ", "P001", "P002", "P003", "P004", "P005")]
        old = ["甲", "乙", "甲", "別の表現\n（訳注）乙。", "乙"]
        new = ["別の表現", "甲", "本文。\n（訳注）乙。\n続き。", "別の表現", "乙"]
        root, _ = self.chapter(terms, [dict(para(i, t), zh="原词") for i, t in enumerate(old, 1)])
        rows = [dict(para(i, t), zh="原词") for i, t in enumerate(new, 1)]
        path = root / "versions/v2/target.json"
        path.parent.mkdir()
        path.write_text(json.dumps(rows), encoding="utf-8")
        default, _ = term_check.report([(root, "v2")])
        self.assertNotIn("优先复核", default)
        out = self.home / "change.md"
        argv = [sys.executable, "-B", term_check.__file__, str(root), "v2",
                "--previous", "v1", "--out", str(out)]
        self.assertEqual(subprocess.run(argv, capture_output=True).returncode, 0)
        heading = out.read_text(encoding="utf-8").split("## 注音冲突")[0]
        self.assertIn("审定译名（2 项）", heading)
        self.assertIn("v1 → v2 P001　术语表第7行“原词”　前版正文“甲”，本版未见", heading)
        self.assertIn("P003　术语表第7行“原词”　前版正文“甲”，本版只在译注中出现", heading)
        for pid in ("P002", "P004", "P005"):
            self.assertNotIn(pid, heading)
        for change in (dict(zh="改动中文"), dict(id="P099")):
            changed = [dict(rows[0], **change), *rows[1:]]
            with self.assertRaises(ValueError):
                list(term_check.lost_terms(terms, rows, changed, "示例"))

    def test_decreased_count_uses_longest_nonoverlapping_literal_forms_in_body(self):
        # Short first, a repeated form, a contained form, and a literal punctuation mark.
        terms = [term(3, "原词", "甲\n甲乙\n乙\n甲乙\n丙+", "こう")]

        def compare(before, after):
            old = [dict(para(1, before), zh="原词与原词")]
            rows = [dict(para(1, after), zh="原词与原词")]
            return list(term_check.lost_terms(terms, old, rows, "对照"))

        changes = compare("甲乙と甲乙。\n（訳注）甲乙。", "甲乙。\n（訳注）甲乙と甲乙。")
        self.assertEqual(len(changes), 1)
        self.assertIn("前版正文“甲乙”。正文合计 2 → 1 处", changes[0])
        self.assertIn("正文合计 2 → 1 处", compare("甲乙と丙+", "丙+")[0])
        self.assertEqual(compare("甲乙と丙+", "乙と甲"), [])
        self.assertEqual(compare("甲乙。\n（訳注）甲乙。", "甲乙。"), [])
        self.assertEqual(compare("甲乙と丙", "甲"), [])
        self.assertEqual(compare("甲", "甲乙と乙"), [])
        self.assertIn("正文合计 2 → 0 处", compare("甲乙と乙", "別の表現")[0])

    def test_cli_writes_findings_but_does_not_overwrite(self):
        root, version = self.chapter([term(2, "乙", "乙", "おつ")], [para(1, "乙", ("乙", "こう"))])
        out = self.home / "report.md"
        argv = [sys.executable, "-B", term_check.__file__, str(root), version, "--out", str(out)]
        self.assertEqual(subprocess.run(argv, capture_output=True).returncode, 1)
        self.assertIn("读音与审定表不符", out.read_text(encoding="utf-8"))
        self.assertEqual(subprocess.run(argv, capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
