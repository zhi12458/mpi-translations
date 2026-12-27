import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import choices
import official as api


class ChoiceTest(unittest.TestCase):
    def setUp(self):
        self.rows = [{"id": "P003", "zh": "先听，再讲。", "ja": "まず聞き、話す。"}]
        self.cases = [
            {
                "id": "P003",
                "anchor": "聞き",
                "choices": {"old": "聞き", "new": "聞いて"},
                "protect": "听的动作",
            },
            {
                "id": "P003",
                "anchor": "話す",
                "choices": {"old": "話す", "new": "語る"},
                "protect": "讲的动作",
            },
        ]

    def test_blind_roundtrip(self):
        data, key = choices.prepare(self.rows, self.cases, [], "x")
        self.assertEqual(data["tasks"][0]["frame"], "まず【　】、〔…〕。")
        self.assertEqual(data["tasks"][1]["frame"], "まず〔…〕、【　】。")
        for leak in ("new", "old", "听的动作", "讲的动作"):
            self.assertNotIn(leak, choices.prompt(data))
        answers = {
            "rows": [
                {
                    "key": k,
                    "choice": next(i for i, n in m.items() if n == "new"),
                    "accuracy": "原意不变",
                    "reading": "敬体",
                }
                for k, m in key.items()
            ]
        }
        dec = choices.validated(self.cases, key, answers)
        out, log = choices.apply(
            self.rows, dec, {"C001": {"value": "聞き", "reason": "保持原来接续"}}
        )
        self.assertEqual(out[0]["ja"], "まず聞き、語る。")
        self.assertEqual(len(log), 1)
        answers["rows"].reverse()
        with self.assertRaises(ValueError):
            choices.validated(self.cases, key, answers)

    def test_duplicate_or_overlapping(self):
        with self.assertRaises(ValueError):
            choices.prepare(self.rows, self.cases * 2, [], "x")
        with self.assertRaises(ValueError):
            choices.prepare([dict(self.rows[0], ja="聞き聞き話す")], self.cases, [], "x")

    def test_extension_does_not_replace_initial_authorization(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            auth = {"limits": {"deepseek": 1, "sakana": 1}}
            api.save(root / "authorization.json", auth)
            original, _ = api.reserve(root, "deepseek", "back", "1")
            prior = (original / "receipt.json").read_bytes()
            grant = {
                "provider": "deepseek",
                "extra": 1,
                "base_sha256": api.sha(api.encode(auth)),
                "approval": "test-only",
                "requests": {"back": "2", "bilingual": "3"},
            }
            api.save(root / "extension-deepseek.json", grant)
            with self.assertRaises(RuntimeError):
                api.reserve(root, "deepseek", "bilingual", "2")
            folder, _ = api.reserve(root, "deepseek", "back", "2")
            self.assertEqual(
                api.load(folder / "receipt.json")["extension_sha256"], api.sha(api.encode(grant))
            )
            self.assertEqual(prior, (original / "receipt.json").read_bytes())
            with self.assertRaises(RuntimeError):
                api.reserve(root, "deepseek", "bilingual", "3")
            self.assertEqual(api.allowance(root, auth, "sakana"), (1, None))
            with self.assertRaises(ValueError):
                api.allowance(root, dict(auth, ids=["P001"]), "deepseek")
