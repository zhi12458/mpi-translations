"""Synthetic revisions only. No external services or trial files."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import review_copies as copies
import word_ja


class ReviewCopiesTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.versions = ["v1", "v2", "v3"]
        self.log = self.root / "work/修订工作记录.docx"
        self.dest = self.root / "交付/回译底稿"
        for v, title, reading in zip(self.versions, ["春", "夏", "秋"], ["き", "もく", "もく"]):
            target = [
                dict(id="P01", zh="标题", ja=title, role="toc1", target="P02"),
                dict(id="P02", zh="标题", ja=title, role="h1"),
                dict(
                    id="P03",
                    zh="字",
                    ja="木",
                    table="A",
                    row=0,
                    col=0,
                    ruby=[dict(base="木", reading=reading)],
                ),
                dict(id="P04", zh="一行\n二行", ja="一行\n二行"),
            ]
            rows = []
            for row in target:
                key = row["id"]
                origin = {"P03": min(v, "v2"), "P04": "v1"}.get(key, v)
                rows.append(
                    dict(
                        id=key,
                        zh=row["zh"],
                        ja=copies.visible(row),
                        version=v,
                        rechecked=origin + " 本轮双模型回译",
                        kind="同义",
                        reason="判断依据" + v,
                        action="处理意见" + v,
                        gpt=f"甲{key}{origin}\n甲续行",
                        deepseek=f"乙{key}{origin}\n乙续行",
                    )
                )
            self.write(v, "target", target)
            self.write(v, "differences", rows)
        self.write("v2", "decisions", {"resolutions": {"P02": "查过依据"}})
        self.final = target
        self.rows = rows

    def write(self, version, name, data):
        folder = self.root / "versions" / version
        folder.mkdir(exist_ok=True, parents=True)
        (folder / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")

    def test_unmodified_draft_has_two_backtranslations_without_revision_log(self):
        check = copies.export(self.root, ["v1"])
        self.assertEqual(check["comments"], 0)
        self.assertEqual(len(list(self.dest.glob("*.md"))), 2)
        self.assertFalse(self.log.exists())
        with self.assertRaises(ValueError):
            copies.export(self.root, ["v3"])

    def test_native_comments_follow_changes_across_versions(self):
        check = copies.export(self.root, self.versions)
        self.assertEqual(check["comments"], 3)
        self.assertEqual(check["sha256"], word_ja.verify(self.log, self.final, False)["sha256"])
        doc = Document(self.log)
        notes = list(doc.comments)
        self.assertEqual(len(notes), 3)
        for i, p in enumerate(doc.element.body.xpath(".//w:p")):
            for tag in ("commentRangeStart", "commentRangeEnd", "commentReference"):
                self.assertEqual(p.xpath(f".//w:{tag}/@w:id"), [str(i)] if i < 3 else [])
        for text in (
            "P02",
            "v1 → v2",
            "v2 → v3",
            "原日文 · 春",
            "原日文 · 夏",
            "判断依据v1",
            "处理意见v3",
            "查过依据",
        ):
            self.assertIn(text, notes[1].text)
        self.assertIn("木〔き〕", notes[2].text)
        self.assertNotIn("v3", notes[2].text)

    def test_backtranslations_trace_to_last_real_check(self):
        copies.export(self.root, self.versions)
        for name, key, other in (("GPT", "gpt", "deepseek"), ("DeepSeek Pro", "deepseek", "gpt")):
            text = (self.dest / f"{name} 中文回译稿.md").read_text(encoding="utf-8")
            self.assertEqual(text.count("## "), 4)
            for row, source in zip(self.rows, ["v3", "v3", "v2", "v1"]):
                self.assertIn(f"## {row['id']} · 回译来源 {source}\n\n" + row[key], text)
                self.assertNotIn(row[other], text)

    def test_incomplete_or_stale_input_cannot_overwrite_output(self):
        copies.export(self.root, self.versions[:2])
        previous = {p: p.read_bytes() for p in [self.log, *self.dest.glob("*.md")]}
        for key, value in (
            ("gpt", ""),
            ("deepseek", "错用其他段落"),
            ("ja", "不一致"),
            ("rechecked", "v2 本轮双模型回译"),
            ("version", "v9"),
        ):
            with self.subTest(key=key):
                changed = [*self.rows[:-1], {**self.rows[-1], key: value}]
                self.write("v3", "differences", changed)
                with self.assertRaises(ValueError):
                    copies.export(self.root, self.versions)
                for path, content in previous.items():
                    self.assertEqual(path.read_bytes(), content)


if __name__ == "__main__":
    unittest.main()
