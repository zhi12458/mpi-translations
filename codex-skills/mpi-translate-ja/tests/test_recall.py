"""Offline fixtures for reader isolation and independent recall verification."""

import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stages
import scoring
from official import encode, load, save, sha


class Recall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "versions/v2"
        self.path = self.root / "work/recall.json"
        self.questions = [
            {"id": "P072", "question": "どんな変化を読み取りましたか。"},
            {"id": "P044", "question": "何を願っていますか。"},
        ]
        self.rows = [
            {"id": "P044", "zh": "隐藏原文", "ja": "幸せを願います。"},
            {"id": "P072", "zh": "私密信息", "ja": "仲よくなりました。"},
        ]
        save(self.folder / "target.json", self.rows)
        src = self.root / "work/selection.json"
        save(src, self.rows)
        save(
            self.root / "authorization.json",
            {
                "ids": ["P044", "P072"],
                "selection_sha256": sha(src.read_bytes()),
                "source_sha256": "abc",
            },
        )
        save(self.root / "inputs/manifest.json", {"source": {"sha256": "abc"}})
        save(self.path, self.questions)

    def test_new_task_core_questions_and_research_scope(self):
        rows = [dict(id=f"P{i:03}", ja="本文です。") for i in range(1, 11)]
        questions = [dict(id=r["id"], question="どう理解しましたか。") for r in rows]
        for mode in ("standard", "focused", "research"):
            save(self.root / "work/mode.json", dict(mode=mode))
            for count in (2, 3, 4, 5, 6, 10):
                save(self.path, questions[:count])
                if mode == "research" or 3 <= count <= 5:
                    self.assertEqual(len(stages.recall_questions(self.root, rows)), count)
                else:
                    with self.assertRaisesRegex(ValueError, "core questions"):
                        stages.recall_questions(self.root, rows)

    def test_prompts(self):
        for role in ("general", "dharma"):
            prompt = stages.post_prompt(self.root, role, self.rows)
            for text in ("P044", "P072", "隐藏原文", "私密信息"):
                self.assertNotIn(text, prompt)
            data = json.loads(prompt.splitlines()[-1])
            self.assertEqual(
                data["questions"],
                [dict(self.questions[0], id="J002"), dict(self.questions[1], id="J001")],
            )
            self.assertIn('"recall"', prompt)
            self.assertEqual(set(data), {"rows", "questions"})
        self.assertNotIn("questions", stages.post_prompt(self.root, "back", self.rows))

    def test_note_review_is_separate_from_visible_blind_text(self):
        label = "逐条核查（訳注）"
        note = "（訳注）ここでは朝です。"
        with patch.object(stages, "glossary", return_value=[]):
            for annotated in (False, True):
                if annotated:
                    self.rows[0]["ja"] += "\n" + note
                for prompt in (stages.post_prompt(self.root, "bilingual", self.rows),
                               scoring.review_prompt(self.rows)):
                    self.assertEqual(label in prompt, annotated)
                    self.assertEqual(note in prompt, annotated)
                for role in ("back", "general", "dharma"):
                    prompt = stages.post_prompt(self.root, role, self.rows)
                    self.assertNotIn(label, prompt)
                    self.assertNotIn("隐藏原文", prompt)
                    self.assertEqual(note in prompt, annotated)

    def test_invalid_questions(self):
        item = self.questions[0]
        for data in (
            [],
            [item, item],
            [dict(item, answer="秘密")],
            [dict(item, id="P002")],
            [dict(item, question="秘密")],
            [dict(item, question="P044 は何ですか。")],
        ):
            save(self.path, data)
            with self.assertRaises(ValueError):
                stages.post_prompt(self.root, "general", self.rows)

    def readers(self, replies):
        for name, role in (("sakana", "general"), ("gpt-dharma", "dharma")):
            prompt = stages.post_prompt(self.root, role, self.rows)
            doc = {
                "role": role,
                "mapping": {"J001": "P044", "J002": "P072"},
                "target_sha256": sha(encode(self.rows)),
            }
            if role == "general":
                doc["request_dir"] = "sakana-001-general"
                path = self.root / "calls" / doc["request_dir"]
                body = encode({"messages": [{"role": "user", "content": prompt}]})
                save(path / "request.json", json.loads(body))
                receipt = {"request_sha256": sha((path / "request.json").read_bytes())}
            else:
                path = self.folder / name
                path.mkdir(exist_ok=True)
                (path / "prompt.txt").write_bytes(prompt.encode())
                receipt = {"prompt_sha256": sha(prompt.encode())}
            result = {"coverage": ["J001", "J002"], "summary": "感想", "issues": []}
            if replies is not None:
                result["recall"] = replies
            stages.validate_review(result, role, list(doc["mapping"]))
            save(path / "output.json", result)
            receipt.update(
                status="complete", output_sha256=sha((path / "output.json").read_bytes())
            )
            save(path / "receipt.json", receipt)
            save(self.folder / (name + ".json"), dict(doc, result=result))

    def test_archived_questions_survive_new_reader_round(self):
        self.readers(
            [{"id": "J002", "answer": "親しく接する。"}, {"id": "J001", "answer": "幸せ。"}]
        )
        save(self.folder / "recall.json", self.questions)
        save(self.path, self.questions[::-1])
        result = stages.check_recall(self.root, "v2")
        self.assertEqual([r["id"] for r in result["rows"]], ["P072", "P044"])
        save(self.folder / "recall.json", self.questions[::-1])
        with self.assertRaises(ValueError):
            stages.check_recall(self.root, "v2")

    def test_receipt_and_question_binding(self):
        self.readers(
            [{"id": "J002", "answer": "仲よくなった。"}, {"id": "J001", "answer": "幸せ。"}]
        )
        report = stages.check_recall(self.root, "v2")
        self.assertEqual(report["rows"][0]["id"], "P072")
        self.assertEqual(report["rows"][1]["sakana"], "幸せ。")
        self.assertEqual(report["rows"][1]["gpt-dharma"], "幸せ。")
        save(self.path, self.questions[::-1])
        with self.assertRaisesRegex(ValueError, "prompt"):
            stages.check_recall(self.root, "v2")
        save(self.path, self.questions)
        path = self.folder / "gpt-dharma.json"
        save(path, dict(load(path), target_sha256="wrong"))
        with self.assertRaisesRegex(ValueError, "edition"):
            stages.check_recall(self.root, "v2")

    def test_save_reader_even_if_recall_is_missing_or_invalid(self):
        a, b = {"id": "J002", "answer": "仲よくなった。"}, {"id": "J001", "answer": "幸せ。"}
        for replies in (
            None,
            [a],
            [b, a],
            [a, a],
            [a, dict(b, answer=" ")],
            [a, dict(b, id="P044")],
        ):
            self.readers(replies)
            with self.assertRaisesRegex(ValueError, "Recall answers"):
                stages.check_recall(self.root, "v2")

    def test_legacy(self):
        self.path.unlink()
        self.readers(None)
        for role in ("general", "dharma"):
            prompt = stages.post_prompt(self.root, role, self.rows)
            self.assertNotIn("recall", prompt)
            self.assertEqual(set(json.loads(prompt.splitlines()[-1])), {"rows"})
