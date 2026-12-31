"""Role alignment, edition-specific evidence and editorial notes. No live calls."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from workflow import relation_hints, review_context
from term_check import draft_questions, title_checks


class RelationChecks(unittest.TestCase):
    def test_changed_boundary_leaves_other_hints_in_place(self):
        parts = [dict(text=s, logic_relation="并列", semantic_roles={"proposition": str(n)})
                 for n, s in enumerate(["甲", "乙", "甲"])]
        self.assertEqual(relation_hints(parts, "甲乙｜甲"), {"2": ("并列", "2")})
        self.assertEqual(len(relation_hints(parts, "甲｜乙｜甲")), 3)

    def test_prior_is_local_and_in_scope(self):
        before = {"a": dict(ja="旧", reason="甲", action="保留"), "b": {}}
        out = review_context([dict(id="a", ja="新")], before, [], ["a"])
        self.assertEqual(out["prior"], {"a": {"same": False, "reason": "甲", "action": "保留"}})

    def test_quote_from_other_id_is_flagged(self):
        now = [dict(id="a", ja="静〔しず〕か"), dict(id="b", ja="別の行")]
        issues = [dict(id="a", ja=q) for q in ["静か", "静〔しず〕か", "別の行", "漏译"]]
        self.assertEqual(review_context(now, {}, issues, ["a"])["check_quote"], [3])

    def test_complete_subtitle_and_partial_match(self):
        src = [dict(id="a", role="subtitle", zh="某课程读本（试行）")]
        t = title_checks(src, [dict(zh="读本", ja="読本", row=5)])
        self.assertEqual(t[0]["status"], "仅局部命中")
        self.assertEqual(t[0]["ja"], [])

    def test_single_note_multiple_positions(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "codex/draft/output.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps({"notes": [dict(id=x, note="名称待核") for x in "abb"]}))
            self.assertEqual(draft_questions(root, [{"id":"a"}, {"id":"b"}]), ["a、b　名称待核"])
