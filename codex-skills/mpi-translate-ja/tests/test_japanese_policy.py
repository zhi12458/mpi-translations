"""Offline checks for role protection, mandatory flags and edition evidence."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import differences
import scoring
import stages
import workflow
from test_scoring import ROWS, found, review


class JapanesePolicy(unittest.TestCase):
    def test_source_roles(self):
        self.assertIn(stages.ROLE_RULE, stages.INSTRUCTIONS["analysis"])
        self.assertNotIn(stages.ROLE_RULE, stages.COMMON)

    def test_same_issue_different_requirement(self):
        a, b = [scoring.score(ROWS, review(ROWS, [found(required=k)])) for k in (False, True)]
        change, = scoring.review_changes(a, b, ROWS, ROWS)
        self.assertEqual(change["prior"], ["A1/L"])
        self.assertEqual(change["current"], ["A1/L/必改"])
        self.assertNotEqual(a["required_roots"], b["required_roots"])

    def test_reversible_edits(self):
        new = [dict(ROWS[0], ja="他の題"), dict(ROWS[1], ja="今、待て。いいの。次に")]
        edits = workflow.edition_edits(ROWS, new, ["P002"])
        self.assertEqual(list(edits), ["P002"])
        text = new[1]["ja"]
        for pos, old, repl in reversed(edits["P002"]["text"]):
            self.assertEqual(text[pos:pos+len(repl)], repl)
            text = text[:pos] + old + text[pos+len(repl):]
        self.assertEqual(text, ROWS[1]["ja"])
        with self.assertRaises(ValueError):
            workflow.edition_edits(ROWS, [dict(new[0], zh="题目")], ["P001"])

    def test_readings_do_not_change_base(self):
        new = [dict(ROWS[0], ruby=[{"base":"題", "reading":"だい"}])]
        self.assertEqual(workflow.edition_edits(ROWS, new, ["P001"]),
                         {"P001":{"text":[], "old_ruby":[]}})
        self.assertEqual(workflow.edition_edits(ROWS, ROWS, ["P001"]), {})

    def test_quote_search(self):
        old = {"ja":"他の文。空〔くう〕であるがゆえに。"}
        row = {"ja":"新文。空であるがゆえに。新文。<例>",
               "reason":"新增「がゆえに」及「空である」「新文」「<例>」", "action":"修改：写「提案」"}
        text = differences._edition_evidence(old, row)
        self.assertIn("「がゆえに」两稿均见", text)
        self.assertIn("「空である」两稿均见", text)
        self.assertIn("「新文」多处", text)
        self.assertIn("「&lt;例&gt;」仅本稿", text)
        self.assertNotIn("提案", text)
