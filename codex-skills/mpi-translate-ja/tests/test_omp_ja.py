"""Offline event fixtures. Never run a model or use the user's configuration."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import omp_ja as omp
from official import load


def events(prompt, session, model="gpt-example", ids=("P001",), stop="stop"):
    out = dict(rows=[dict(id=x, ja="静かです。") for x in ids], ruby_terms=[], notes=[])
    messages = [
        dict(type="session", id=session),
        dict(type="message_end", message=dict(role="user", content=prompt)),
        dict(type="turn_end", message=dict(model=model, provider="openai", stopReason=stop,
             content=[dict(type="text", text=json.dumps(out))])),
    ]
    return b"\n".join(omp.encode(x) for x in messages)


class TestOmp(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_independent_outputs_and_replay(self):
        seen = []
        def respond(cmd, **kw):
            self.assertTrue(set(omp.FLAGS) <= set(cmd))
            self.assertIn("openai/gpt-example", cmd)
            self.assertIn("high", cmd)
            self.assertNotIn("DEEPSEEK_API_KEY", kw["env"])
            self.assertNotIn("SAKANA_API_KEY", kw["env"])
            prompt = kw["input"].decode()
            seen.append(prompt)
            return events(prompt, str(len(seen)))
        args = self.root, "原文", "gpt-example", "high", ["P001"]
        with patch.object(omp, "runtime", return_value=("omp", "future")), patch.object(
                omp.subprocess, "check_output", side_effect=respond):
            a = omp.translate(*args)
            self.assertEqual(a, omp.translate(*args))
            self.assertEqual(len(seen), 2)
            self.assertNotIn("静か", seen[0])
            self.assertIn("静か", seen[1])
            self.assertEqual(load(self.root / "omp/polish/receipt.json")["prior"], "1")
            with self.assertRaises(ValueError):
                omp.translate(self.root, "变化", *args[2:])

    def test_invalid_evidence(self):
        for n, raw in enumerate((events("输入", "a", model="other"), events("输入", "a", ids=()),
                                 events("输入", "a", stop="length"), events("错", "a"),
                                 events("输入", "prior"))):
            with self.subTest(n=n), patch.object(omp.subprocess, "check_output", return_value=raw):
                with self.assertRaises(ValueError):
                    omp.turn(self.root / str(n), "输入", "gpt-example", "high", "omp",
                             "test", ["P001"], "prior")
                self.assertEqual(load(self.root / str(n) / "receipt.json")["status"], "failed")

    def test_missing_flags(self):
        with patch.object(omp.subprocess, "check_output", side_effect=[b"omp/new", b"--print"]):
            with self.assertRaises(ValueError):
                omp.check("test")
