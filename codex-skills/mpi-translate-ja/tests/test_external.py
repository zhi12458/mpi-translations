"""Synthetic requests only, with no credential lookup or network use."""

import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import official as o
import semantics
import stages


class FakeStream:
    def __enter__(self):
        return iter(self.lines)

    def __exit__(self, *args):
        return False

    def __init__(self, stop=True, model="deepseek-flash"):
        obj = {
            "id": "mock-id",
            "model": model,
            "choices": [
                {"delta": {"content": '{"rows":[1]}'}, "finish_reason": "stop" if stop else "length"}
            ],
        }
        self.lines = [b"data: " + o.encode(obj), b"data: [DONE]"]


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r = Path(tmp.name)
        self.auth = {"ids": ["P003"], "limits": {"deepseek": 2, "sakana": 1}}
        o.save(self.r / "authorization.json", self.auth)

    def test_concurrent_limits_are_separate(self):
        def run(i):
            try:
                o.reserve(self.r, "deepseek", "back", str(i))
                return 1
            except RuntimeError:
                return 0

        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(run, range(11))), 2)
        o.reserve(self.r, "sakana", "general", "c")
        with self.assertRaises(RuntimeError):
            o.reserve(self.r, "sakana", "general", "d")

    @patch.object(o, "secret", return_value="mock")
    @patch.object(o.omp_ja, "runtime", return_value=("omp", "future"))
    @patch.object(o.omp_ja, "deepseek")
    def test_stop_retry_cache(self, op, runtime, secret):
        op.side_effect = [RuntimeError("Incomplete provider response"), ({"rows": [1]}, "s1", {})]

        def run(retry=False):
            return o.call(self.r, "analysis", "mock", lambda x: None, retry)

        with self.assertRaises(RuntimeError):
            run()
        with self.assertRaises(RuntimeError):
            run()
        self.assertEqual(run(True), run())
        self.assertEqual(op.call_count, 2)
        self.assertEqual(len(list((self.r / "calls").glob("*/receipt.json"))), 2)

    def test_sakana_stop(self):
        with FakeStream(False, "sakana-namazu") as lines, self.assertRaises(RuntimeError):
            o.stream_body(lines, self.r, {})
        with FakeStream(True, "sakana-namazu") as lines:
            self.assertEqual(o.stream_body(lines, self.r, {}), {"rows": [1]})

    def test_role_payload_and_corrections(self):
        rows = [
            {
                "id": "P00" + str(i),
                "zh": "中文秘密",
                "ja": "日語です。",
                "en": "eng_marker",
                "ruby": [{"base": "日語", "reading": "にちご"}],
                "notes": "prior_reviews",
            }
            for i in range(6)
        ]
        changed = [dict(r) for r in rows]
        changed[2]["ja"] = "日語。"
        self.assertEqual(stages.changed_window(changed, rows), changed[1:4])
        self.assertEqual(stages.changed_window(rows, rows), [])
        for role in ("back", "general", "dharma"):
            payload = stages.post_prompt(self.r, role, rows).splitlines()[-1]
            for invalid in ("中文秘密", "eng_marker", "prior_reviews", "P002"):
                self.assertNotIn(invalid, payload)
            self.assertIn("日語〔にちご〕", payload)
            self.assertIn("J001", payload)

    def test_ids_and_roles(self):
        for ids in (["P1"], ["P1", "P1"], ["P2", "P1"]):
            with self.assertRaises(ValueError):
                stages.validate_review(
                    {"coverage": ids, "issues": [], "summary": "x"}, "general", ["P1", "P2"]
                )
        with self.assertRaises(ValueError):
            stages.validate_review({"rows": [{"id": "P1", "back": ""}]}, "back", ["P1"])

    def test_english_omitted_or_stale(self):
        path = self.r / "input.docx"
        path.write_bytes(b"not a real file")
        o.save(self.r / "inputs/manifest.json", {})
        self.assertEqual(semantics.english(self.r, path), [])
        o.save(self.r / "inputs/manifest.json", {"english": {"sha256": "outdated"}})
        self.assertEqual(semantics.english(self.r, path), [])
        self.assertEqual(semantics.english(self.r, None), [])

    def test_chinese_boundaries(self):
        for s in [
            "「有两点。」后面呢？",
            "只此一句",
            "“什么？”她问：“为什么？”",
            "一、标题",
            "第一，吃饭；第二，行走。",
        ]:
            self.assertEqual("".join(semantics.clauses(s)), s)

    def test_tamper(self):
        p = self.r / "work/selection.json"
        o.save(p, [{"id": "P003", "zh": "原文", "en": "other"}])
        self.auth["selection_sha256"] = o.sha(p.read_bytes())
        o.save(self.r / "authorization.json", self.auth)
        self.assertEqual(stages.selection(self.r), [{"id": "P003", "zh": "原文"}])
        o.save(p, [{"id": "P003", "zh": "其他"}])
        with self.assertRaises(ValueError):
            stages.selection(self.r)
