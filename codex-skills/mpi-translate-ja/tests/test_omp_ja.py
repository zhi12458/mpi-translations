"""No real provider, login, keys or manuscript."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import omp_ja
import mpi_deepseek as omp


def events(prompt="材料", model="deepseek-flash", provider="deepseek", stop="stop"):
    messages = [
        dict(type="session", id="sample"),
        dict(type="message_end", message=dict(role="user", content=prompt)),
        dict(type="turn_end", message=dict(model=model, provider=provider, stopReason=stop,
             content=[dict(type="text", text='{"rows": []}')])),
    ]
    return b"\n".join(json.dumps(x).encode() for x in messages)


class TestOmp(unittest.TestCase):
    def test_only_deepseek_credentials_and_provider(self):
        def respond(cmd, **kw):
            self.assertTrue(set(omp.FLAGS) <= set(cmd))
            self.assertIn("deepseek/deepseek-flash", cmd)
            self.assertNotIn("fixture-key", cmd)
            self.assertEqual(kw["env"]["DEEPSEEK_API_KEY"], "fixture-key")
            for k in ("OPENAI_API_KEY", "CODEX_HOME", "SAKANA_API_KEY", "OMP_AGENT_DIR"):
                self.assertNotIn(k, kw["env"])
            self.assertEqual(kw["env"]["HOME"], kw["cwd"])
            return events()
        with patch.dict(os.environ, OPENAI_API_KEY="dummy", CODEX_HOME="dummy",
                        OMP_AGENT_DIR="dummy", SAKANA_API_KEY="dummy"), patch.object(
                        omp.subprocess, "check_output", side_effect=respond) as send:
            data, session, _ = omp_ja.deepseek("omp", "fixture-key", "deepseek-flash", "high", "材料")
            self.assertEqual((data, session), ({"rows":[]}, "sample"))
            with self.assertRaises(ValueError):
                omp_ja.deepseek("omp", "fixture-key", "gpt-next", "high", "材料")
            send.assert_called_once()

    def test_invalid_evidence(self):
        for raw in (events(model="other"), events(stop="length"), events("错"), events(provider="openai"),
                    events() + b'\n{"type":"tool_execution_start"}'):
            with self.assertRaises(ValueError):
                omp.parse(raw, "材料", "deepseek-flash")

    def test_missing_flags(self):
        with patch.object(omp.subprocess, "check_output", side_effect=[b"omp/new", b"--print"]):
            with self.assertRaises(ValueError):
                omp.check("test")
