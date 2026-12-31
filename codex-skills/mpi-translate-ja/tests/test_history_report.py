"""Offline report examples use invented bilingual fragments and ratings."""

import sys
import unittest
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import history_report
from scoring import RUBRIC


def sample():
    levels = {"L": 0, "M": 0, "S": 0}
    items = {k: dict(N=45, score=weight, **levels) for k, (_, weight) in RUBRIC.items()}
    full = {
        "items": items,
        "counts": {"A": levels, "R": levels},
        "A": 50,
        "R": 50,
        "T": 100,
        "provisional": False,
    }
    old = deepcopy(full)
    old["items"]["A1"].update(score=8, L=1)
    old.update(A=48, T=98)
    old["counts"]["A"]["L"] = 1
    results = {
        "rule_version": "模拟手册",
        "manual_sha256": "f" * 64,
        "scope_sha256": "a" * 64,
        "targets": {"v2": "2" * 64, "v3": "3" * 64, "v4": "4" * 64},
        "historical": {"v2": full, "v3": old, "v4": full},
        "paired": {"v2": old, "v3": old, "v4": full},
    }
    results["cases"] = [
        {
            "unit": "P002.4",
            "zh": "请稍等片刻。",
            "key": "K01",
            "item": "A1",
            "refs": ["v3:1"],
            "status": {"v2": "基线追认", "v3": "新发现", "v4": "已修复"},
            "versions": {
                "v2": ["L", "すぐです。"],
                "v3": ["L", "すぐです。"],
                "v4": ["-", "少々お待ちください。"],
            },
            "reason": "恢复请求的语气。",
        }
    ]
    notes = {
        "title": "日语开示 · 多版试译对照",
        "intro": "依原文逐句检验。",
        "caveats": ["合成示例。"],
        "edits": [
            {
                "id": "P002",
                "zh": "请稍等片刻。",
                "v2": "すぐです。",
                "v3": "すぐです。",
                "v4": "少々お待ちください。",
                "reason": "保留礼貌请求。",
            }
        ],
        "recall": [
            {
                "id": "P002",
                "question": "何を頼まれましたか。",
                "sakana": "少し待つことです。",
                "gpt-dharma": "しばらく待つことです。",
                "decision": "两者均理解了等待的要求。",
            }
        ],
    }
    return results, notes


class Markup(HTMLParser):
    def __init__(self, doc):
        super().__init__()
        self.ids, self.targets, self.tags = [], [], []
        self.feed(doc)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attr = dict(attrs)
        if "id" in attr:
            self.ids.append(attr["id"])
        if "href" in attr:
            self.targets.append(attr["href"])


class HistoryReport(unittest.TestCase):
    def test_reference_edition(self):
        result, notes = sample()
        self.assertIn("v4 较 v2", history_report.render(result, dict(notes, baseline="v2")))
        with self.assertRaises(ValueError):
            history_report.render(result, dict(notes, baseline="none"))

    def test_rejudged_baseline_and_critical_question_visible(self):
        result, notes = sample()
        result["frozen_baseline"] = {"v2": result["historical"]["v2"]}
        result["adjudicator"] = "session <abc>"
        case = result["cases"][0]
        case["versions"]["v4"][0] = "U"
        case["status"]["v4"] = "关键待确认"
        case["review"] = dict(source="匿名复核", impact="语气", counterevidence="<上下文>",
                              reason="待核原话", decision="U", critical=True)
        result["paired"]["v4"].update(provisional=True, critical_pending=["K01"])
        result["paired"]["v4"]["items"]["A1"].update(U=1, P=2)
        page = history_report.render(result, notes)
        for text in ("上轮封存复算", "session &lt;abc&gt;", "关键待确认，未通过 K01",
                     "偏好 2", "待确认 1", "匿名复核", "&lt;上下文&gt;", "待核原话"):
            self.assertIn(text, page)

    def test_focus_requires_evidence_and_escapes_quotes(self):
        result, notes = sample()
        row = {"id": "P002", "heading": "人物", "passed": False,
               "quotes": [{"label": "读者", "text": "<test>"}], "reason": "缺人物"}
        notes["focus"] = [row]
        page = history_report.render(result, notes)
        self.assertIn('id="focus"', page)
        self.assertIn("&lt;test&gt;", page)
        self.assertIn("仍需核对", page)
        row["quotes"] = []
        with self.assertRaises(ValueError):
            history_report.render(result, notes)

    def test_complete_report(self):
        result, notes = sample()
        expected = deepcopy((result, notes))
        doc = history_report.render(result, notes)
        tree = Markup(doc)
        self.assertEqual(len(tree.ids), len(set(tree.ids)))
        self.assertTrue(all(url.startswith("#") and url[1:] in tree.ids for url in tree.targets))
        self.assertEqual(tree.tags.count("details"), 3)
        self.assertEqual(tree.tags.count("table"), 4)
        for phrase in (
            "v4 较 v3",
            "已修复",
            "新发现",
            "v3:1",
            "恢复请求的语气。",
            "保留礼貌请求。",
            "少し待つことです。",
            "しばらく待つことです。",
            "合成示例。",
            "4" * 64,
        ):
            self.assertIn(phrase, doc)
        self.assertEqual(expected, (result, notes))

    def test_only_included_sections_rendered(self):
        result, _notes = sample()
        doc = history_report.render(result)
        self.assertNotIn("读者复述", doc)
        self.assertNotIn("逐句择优", doc)
        self.assertIn("跨版疑点", doc)
        del result["paired"], result["cases"]
        tree = Markup(history_report.render(result))
        self.assertNotIn("query", tree.ids)
        self.assertEqual(tree.tags.count("table"), 2)

    def test_notes_and_citations_are_data(self):
        result, notes = sample()
        payload = '</summary><script>window.bad=1</script><img src="file://local">'
        result["cases"][0]["reason"] = payload
        notes.update(title=payload, caveats=[payload])
        notes["recall"][0]["sakana"] = payload
        doc = history_report.render(result, notes)
        self.assertNotIn(payload, doc)
        self.assertEqual(doc.count("&lt;script&gt;window.bad=1"), 5)
        self.assertEqual(Markup(doc).tags.count("script"), 1)
        self.assertNotIn("img", Markup(doc).tags)


if __name__ == "__main__":
    unittest.main()
