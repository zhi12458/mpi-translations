import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import choices
import polish
from official import encode, load, save, sha


class TestPolish(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "id": "P033",
                "zh": "愿文",
                "ja": "願文",
                "ruby": [{"base": "願文", "reading": "がんもん"}],
                "note": "private",
            },
            {"id": "P042", "zh": "愿我快乐。", "ja": "幸せになりますように。"},
        ]
        self.result = {
            "coverage": ["J001", "J002"],
            "issues": [{"id": "J002", "quote": "幸せ", "reason": "対象", "fix": "要確認"}],
            "recurrence": {"ids": ["J001", "J002"], "note": "見出しと願いの言葉"},
            "terms": {"ids": [], "note": "特になし"},
        }
        self.cases = [
            {
                "id": "P042",
                "anchor": "幸せ",
                "choices": {"base": "幸せ", "new": "私が幸せ"},
                "protect": "祝愿自己",
            }
        ]
        self.selection = {
            "base_sha256": sha(encode(self.rows)),
            "candidates_sha256": sha(encode(self.cases)),
            "decisions": [
                dict(self.cases[0], key="C001", suggestion="私が幸せ", pick="new",
                     codes={"1": "base", "2": "new"}, accuracy="我", reading="自然")
            ],
        }

    def test_editor_sees_only_visible_text(self):
        request = polish.prompt(self.rows)
        for private in ("P033", "P042", "愿文", "愿我快乐", "private", "祝愿自己"):
            self.assertNotIn(private, request)
        self.assertEqual(json.loads(request.splitlines()[-1]), [
            {"id": "J001", "ja": "願文〔がんもん〕"},
            {"id": "J002", "ja": "幸せになりますように。"},
        ])
        self.assertEqual(polish.validate(self.rows, self.result), {"J001": "P033", "J002": "P042"})

    def test_incomplete_or_unbound_review(self):
        for change in (
            {"coverage": ["J002"]},
            {"coverage": ["J002", "J001"]},
            {"coverage": ["J001", "J001"]},
            {"issues": [dict(self.result["issues"][0], quote="別の文")]},
            {"issues": [dict(self.result["issues"][0], id="J001")]},
            {"recurrence": {"ids": ["J003"], "note": "不明"}},
            {"terms": {"ids": [], "note": " "}},
            {"terms": {}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                polish.validate(self.rows, dict(self.result, **change))

    def test_require_actual_choice_and_evidence(self):
        expected = polish.template(self.rows, self.cases, self.selection, {})
        passed = dict(expected[0], evidence="私が 明示自己", **{"pass": True})
        polish.verify(expected, [passed])
        for invalid in ([], [passed, passed], [dict(passed, protect="错")],
                        [dict(passed, evidence=" ")], [dict(passed, **{"pass": False})],
                        [dict(passed, **{"pass": "true"})]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                polish.verify(expected, invalid)
        overrides = {"C001": {"value": "自分が幸せ", "reason": "改写"}}
        with self.assertRaises(ValueError):
            polish.verify(polish.template(self.rows, self.cases, self.selection, overrides), [passed])
        with self.assertRaises(ValueError):
            polish.template(self.rows, [dict(self.cases[0], protect="变化")], self.selection, {})

    def test_check_actual_application(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root = Path(d)
            dest = root / "versions/v2"
            save(root / "versions/v1/target.json", self.rows)
            save(root / "work/selection.json", self.rows)
            save(root / "inputs/manifest.json", {"source": {"sha256": "test"}})
            save(root / "authorization.json", {
                "ids": ["P033", "P042"],
                "source_sha256": "test",
                "selection_sha256": sha((root / "work/selection.json").read_bytes()),
            })
            save(dest / "editor.json", self.result)
            args = ["polish.py", d, "v1", "v2"]
            with patch.object(sys, "argv", args + ["review", "--result", str(dest / "editor.json")]):
                polish.main()
            self.assertEqual(load(dest / "polish.json")["source"], "imported")
            save(dest / "candidates.json", self.cases)
            save(dest / "selection.json", self.selection)
            save(dest / "overrides.json", {})
            approvals = polish.template(self.rows, self.cases, self.selection, {})
            approvals[0].update({"pass": True, "evidence": "私が 明示自己"})
            save(dest / "protection.json", approvals)
            target, log = choices.apply(self.rows, self.selection["decisions"], {})
            save(dest / "target.json", target)
            save(dest / "revision-record.json", log)
            with patch.object(sys, "argv", args + ["check"]):
                polish.main()
                save(dest / "target.json", self.rows)
                with self.assertRaises(ValueError):
                    polish.main()

                glossary = root / "inputs/glossary.json"
                save(glossary, [{"ja": "随喜の心", "reading": "ずいきのこころ"}])
                save(root / "inputs/manifest.json", {
                    "source": {"sha256": "test"}, "artifacts": {"glossary.json": sha(glossary.read_bytes())}
                })
                override = {"C001": dict(value="随喜の心", reason="术语核对",
                                         add_ruby=[dict(base="随喜の心", reading="ずいきのこころ")])}
                save(dest / "overrides.json", override)
                approvals = polish.template(self.rows, self.cases, self.selection, override)
                approvals[0].update({"pass": True, "evidence": "读音核对"})
                save(dest / "protection.json", approvals)
                target, log = choices.apply(self.rows, self.selection["decisions"], override, root=root)
                save(dest / "target.json", target)
                save(dest / "revision-record.json", log)
                polish.main()
                glossary.write_text("[]")
                with self.assertRaisesRegex(ValueError, "glossary"):
                    polish.main()

    def test_approval_binds_added_ruby_as_well_as_text(self):
        mark = {"base": "随喜の心", "reading": "ずいきのこころ"}
        override = {"C001": dict(value="随喜の心", reason="术语核对", add_ruby=[mark])}
        expected = polish.template(self.rows, self.cases, self.selection, override)
        self.assertEqual(expected[0]["add_ruby"], [mark])
        approved = dict(expected[0], evidence="审定读音", **{"pass": True})
        polish.verify(expected, [approved])
        changed = dict(approved, add_ruby=[dict(mark, reading="違い")])
        with self.assertRaises(ValueError):
            polish.verify(expected, [changed])
        del override["C001"]["add_ruby"]
        with self.assertRaises(ValueError):
            polish.verify(polish.template(self.rows, self.cases, self.selection, override), [approved])
        del approved["add_ruby"]
        with self.assertRaises(ValueError):
            polish.verify(expected, [approved])
