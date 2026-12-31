"""A fresh assessment can contest an unchanged span without requesting another backtranslation."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from workflow import _aligned_units, _review_ids, difference_rows


class CurrentEvidenceTests(unittest.TestCase):
    def test_new_bilingual_and_score_evidence_in_source_order(self):
        scope = {"paragraphs": list("abcdefg"), "joins": {"J1": ["a", "甲", "b", "乙"]}}
        items = [{"item": "R5", "unit": "J1"}, {"item": "A2", "unit": "d.23"},
                 {"item": "R6", "unit": "e"}]
        self.assertEqual(
            _review_ids(scope, ["g"], [{"id": "d"}, {"id": "c"}], items), list("abcdeg")
        )
        with self.assertRaises(ValueError):
            _review_ids(scope, ["g"], [{"id": "X"}], [])

    def test_new_judgment_old_backs_unchanged_without_flattening_source(self):
        text = "原文。\n第二\t句。\n"
        units = _aligned_units(text, ["原文。", "第二句。"])
        self.assertEqual(units, ["原文。", "\n第二\t句。\n"])
        source = dict(id="A", zh=units, ja="訳", gpt="甲", deepseek="乙", rechecked="v1 本轮双模型回译")
        past = {"A": dict(source, reason="旧结论", kind="等义", action="保留")}
        decision = dict(id="A", reason="第二句关系改变", kind="日译偏差", action="修改：补足受事")
        data = dict(check_ids=["A"], rows=[source])
        result, = difference_rows("v2", data, past, {"rows": [decision]})
        self.assertEqual(result["reason"], decision["reason"])
        self.assertEqual(result["zh"], text)
        self.assertEqual(result["rechecked"], source["rechecked"])
        self.assertEqual(past["A"]["reason"], "旧结论")
        with self.assertRaises(ValueError):
            difference_rows("v2", data, past, {"rows": []})

    def test_invalid_split(self):
        for units in ([], ["变"], ["第"], ["第一", "三"]):
            with self.assertRaises(ValueError):
                _aligned_units("第一", units)


class SourceAnchorTests(unittest.TestCase):
    def test_only_a_verified_list_separator_can_be_relocated(self):
        from tempfile import TemporaryDirectory
        from official import encode, save, sha
        from semantics import _checked_anchor

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = "甲、乙、丙。"
            row = {"id": "P001", "evidence": "甲、乙和丙"}
            review = {"decision": "accept", "constraint": "三者并列"}
            def bind():
                save(root / "work/quote-locations.json", {"P001": {
                    "exact": src[:-1], "reason": "核实为并列项",
                    "review_sha256": sha(encode([src, row, review])),
                }})
            with self.assertRaises(ValueError):
                _checked_anchor(root, src, row, review)
            bind()
            _checked_anchor(root, src, row, review)
            with self.assertRaises(ValueError):
                _checked_anchor(root, src, row, dict(review, constraint="修订"))
            row["evidence"] = "甲、乙、丁"
            bind()
            with self.assertRaises(ValueError):
                _checked_anchor(root, src, row, review)
