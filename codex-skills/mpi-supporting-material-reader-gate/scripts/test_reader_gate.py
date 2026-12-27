import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from reader_gate import check, sanitize


class ReaderGateTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.target, self.reader, *self.replies = [
            Path(root.name, name) for name in ("target.dj", "reader", "general", "dharma")
        ]
        self.target.write_text("Heading\n\nSee https://example.org/中文\n", encoding="utf-8")
        data = sanitize(self.target)
        self.reader.write_bytes(data)
        self.reply = dict(input_sha256=hashlib.sha256(data).hexdigest(), blockers=[], suggestions=[])
        for path in self.replies:
            path.write_text(json.dumps(self.reply))

    def test_keeps_line_numbers_and_removes_urls(self):
        self.assertEqual(self.reader.read_bytes(), b"P000 Heading\nP001 \nP002 See")
        self.assertEqual(check(self.target, self.reader, self.replies)["blocker_count"], 0)

    def test_never_silences_blockers(self):
        self.reply.update(blockers=["P000 ambiguous"], suggestions=["P002 style"])
        self.replies[1].write_text(json.dumps(self.reply))
        self.assertEqual(check(self.target, self.reader, self.replies)["blocker_count"], 1)

    def test_stale_text_or_reused_reply(self):
        with self.assertRaises(ValueError):
            check(self.target, self.reader, self.replies[:1]*2)
        self.target.write_text("Edited")
        with self.assertRaises(ValueError):
            check(self.target, self.reader, self.replies)

    def test_reject_bad_evidence(self):
        for diff in (dict(input_sha256="old"), dict(blockers=None), dict(verdict="pass")):
            self.replies[0].write_text(json.dumps({**self.reply, **diff}))
            with self.assertRaises(ValueError):
                check(self.target, self.reader, self.replies)

    def test_contamination(self):
        for text in ("中文", "old draft", "GPT-6", "DeepSeek", "reviewer comments", ""):
            self.target.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                sanitize(self.target)


if __name__ == "__main__":
    unittest.main()
