"""Offline checks with invented notes, source quotations and target text."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import note_check
from official import save, sha
from scoring import make_scope


class NoteCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.version = self.root / "versions/v6"
        self.document = self.version / "translation-notes.json"
        self.target = self.version / "target.json"
        self.rows = [
            dict(id="P1", zh="先去小院。再过桥。",
                 ja="まず庭へ行きます。\n（訳注）この庭は裏庭です。\n次に橋を渡ります。"),
            dict(id="P2", zh="小院是指后院。桥是木桥。",
                 ja="この庭は裏庭のことで、橋は木橋です。\n（訳注）先ほどの橋のことです。"),
        ]
        source = self.root / "work/selection.json"
        save(source, [dict(id=r["id"], zh=r["zh"]) for r in self.rows])
        save(self.root / "authorization.json",
             dict(ids=["P1", "P2"], source_sha256="doc", selection_sha256=sha(source.read_bytes())))
        save(self.root / "inputs/manifest.json", {"source": {"sha256": "doc"}})
        save(self.target, self.rows)
        self.data, _ = note_check.template(self.root, "v6")
        first, second = self.data["notes"]
        first.update(sources=[dict(id="P1", quote="去小院"), dict(id="P2", quote="小院是指后院")],
                     reason="后文明确说明小院所指。", limit="只解释这座小院的位置。")
        second.update(sources=[dict(id="P1", quote="再过桥。")],
                      reason="前文只提到一座桥。", limit="不涉及其他处的桥。")
        save(self.document, self.data)

    def check(self):
        return note_check.check_notes(self.root, "v6")

    def test_cross_paragraph_and_final_note(self):
        result = self.check()
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["ids"], ["P1", "P2"])
        for key in ("source_sha256", "target_sha256"):
            self.assertEqual(result[key], make_scope(self.rows)[key])

    def test_malformed_or_misplaced_note(self):
        for ja in ["（訳注）注。\n本文。", "本文。（訳注）注。", "本文。\n（訳注）",
                   "本文。\n(訳注)注。", "本文。\n（譯註）注。", "本文。\n（訳注）注。（訳注）注。",
                   "本文。\n（訳者注）注。", "本文。\n（译注：説明）", "本文。\n（訳注）注。\r",
                   "本文。\n（訳注1）正式名。", "本文。\n【訳注１】正式名。",
                   "本文の\n（訳注）注。\n途中です。"]:
            with self.subTest(ja=ja), self.assertRaises(ValueError):
                list(note_check.visible_notes([dict(id="P1", ja=ja)]))

    def test_marker_in_prose_is_not_a_note(self):
        rows = [dict(id="P1", ja="本文の訳注について説明します。")]
        self.assertEqual(list(note_check.visible_notes(rows)), [])

    def test_no_notes_requires_no_file_but_rejects_stale_entries(self):
        self.document.unlink()
        with self.assertRaises(ValueError):
            self.check()
        for row in self.rows:
            row["ja"] = row["ja"].splitlines()[0]
        save(self.target, self.rows)
        self.assertEqual(self.check()["count"], 0)
        save(self.document, dict(self.data, target_sha256=self.check()["target_sha256"]))
        with self.assertRaises(ValueError):
            self.check()

    def test_exact_visible_order_scope_and_evidence(self):
        first, second = self.data["notes"]
        for notes in [[first], [first, first], [second, first], [first, first, second]]:
            save(self.document, dict(self.data, notes=notes))
            with self.assertRaises(ValueError):
                self.check()
        for change in [dict(note="（訳注）違う注。"), dict(id="P2"), dict(scope="approved"),
                       dict(approved=True), dict(reason=" "), dict(limit=None), dict(sources=[])]:
            save(self.document, dict(self.data, notes=[dict(first, **change), second]))
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check()

    def test_every_quote_must_be_contiguous_in_its_declared_source(self):
        sources = self.data["notes"][0]["sources"]
        for pid, text in [("P1", "小院是指后院"), ("P2", "小院后院"), ("P2", "。"),
                          ("P2", ""), ("P3", "小院是指后院")]:
            sources[-1] = dict(id=pid, quote=text)
            save(self.document, self.data)
            with self.subTest(pid=pid, text=text), self.assertRaises(ValueError):
                self.check()

    def test_edition_and_frozen_source(self):
        for key in ("version", "source_sha256", "target_sha256"):
            save(self.document, dict(self.data, **{key: "old"}))
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check()
        save(self.document, self.data)
        self.rows[0]["ruby"] = [dict(base="庭", reading="にわ")]
        save(self.target, self.rows)
        with self.assertRaises(ValueError):
            self.check()
        self.rows[0]["zh"] = "换了中文。"
        save(self.target, self.rows)
        with self.assertRaisesRegex(ValueError, "Original or sequence changed"):
            self.check()

    def test_cli_writes_only_json_and_rejects_blank_template(self):
        command = [sys.executable, note_check.__file__, str(self.root), "v6"]
        output = subprocess.check_output(command + ["--template"])
        self.assertEqual(json.loads(subprocess.check_output(command)), self.check())
        self.document.write_bytes(output)
        result = subprocess.run(command, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("error", json.loads(result.stdout))
