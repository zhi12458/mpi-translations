"""Offline tests of edition comparison. The examples are invented, not approved prose."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import history_ja
import scoring

NAMES = ["e1", "e2", "e3"]


def finding(unit, quote, item="A1", severity="L"):
    return {
        "root": "F",
        "unit": unit,
        "item": item,
        "severity": severity,
        "ja_quote": quote,
        "level": 2,
        "required": False,
        "reason": "合成偏差",
        "suggestion": "核对",
    }


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class TestHistory(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.build()

    def build(self):
        previous = None
        for version in NAMES:
            rows = [
                {
                    "id": "P1",
                    "zh": "稍等。",
                    "ja": "お待ちください。" if version == "e3" else "すぐです。",
                },
                {
                    "id": "P2",
                    "zh": "坐。",
                    "ja": "座ってください。" if version == "e1" else "立ってください。",
                },
            ]
            findings = []
            if version == "e2":
                findings = [finding("P1.1", "すぐです"), dict(finding("P2.1", "立って"), root="G")]
            if version == "e3":
                findings = [
                    finding("P2.1", "立って"),
                    dict(finding("P2.1", "ください", "R3", "P"), root="G"),
                ]
            scope = scoring.make_scope(rows)
            review = dict(
                scope,
                accuracy_assessable=True,
                materials_complete=True,
                coverage=["P1", "P2"],
                strengths=[],
                issues=findings,
            )
            previous = scoring.score(rows, review, previous)
            folder = self.root / "versions" / version
            folder.mkdir(parents=True, exist_ok=True)
            write(folder / "aligned.json", rows)
            write(folder / "score.json", previous)

    def ledger(self):
        result = history_ja.compare(self.root, NAMES, template=True)
        first, second, third = result["cases"]
        first.update(reason="前两版同样偏离，末版恢复指令。")
        first["versions"].update(e1=["L", "すぐです"], e3=["-", "お待ちください"])
        second.update(reason="第二版新增的问题延续至第三版。")
        second["refs"] += third["refs"]
        second["versions"].update(e1=["-", "座って"], e3=["L", "立って"])
        result["cases"].pop()
        return result

    def test_paired_vs_recorded_later_discovery_and_repair(self):
        before = history_ja.compare(self.root, NAMES)
        self.assertNotIn("paired", before)
        result = history_ja.compare(self.root, NAMES, self.ledger())
        self.assertEqual(before["historical"], result["historical"])
        self.assertEqual(result["cases"][0]["zh"], "稍等。")
        self.assertEqual(
            result["cases"][0]["status"], {"e1": "基线追认", "e2": "新发现", "e3": "已修复"}
        )
        self.assertEqual(
            result["cases"][1]["status"], {"e1": "无此问题", "e2": "新增", "e3": "遗留"}
        )
        self.assertEqual(list(result["references"]), ["e2:1", "e2:2", "e3:1"])
        self.assertEqual(result["historical"]["e1"]["A"], 50)
        self.assertEqual(result["paired"]["e1"]["A"], 48)
        self.assertEqual(result["paired"]["e2"]["counts"]["A"]["L"], 2)
        self.assertEqual(result["paired"]["e3"]["items"]["R3"]["P"], 1)
        self.assertEqual(result["paired"]["e3"]["R"], 50)

    def test_no_auto_resolution_or_ledger_rebinding(self):
        original = self.ledger()
        for change in [
            lambda d: d["cases"].pop(),
            lambda d: d["cases"][0].update(reason=" "),
            lambda d: d["cases"][0]["versions"].pop("e3"),
            lambda d: d["cases"][0]["versions"].update(e3=["?", "お待ち"]),
            lambda d: d["cases"][0]["versions"].update(e3=["-", "立って"]),
            lambda d: d["cases"][1]["refs"].append("e3:1"),
            lambda d: d["cases"][0].update(unit="P2.1"),
            lambda d: d["targets"].update(e1="other"),
            lambda d: d["reports"].update(e2="other"),
            lambda d: d.pop("reports"),
            lambda d: d.pop("scope_sha256"),
        ]:
            data = deepcopy(original)
            change(data)
            with self.assertRaises(ValueError):
                history_ja.compare(self.root, NAMES, data)

    def test_stale_score_tampering_and_noncontiguous_versions(self):
        with self.assertRaises(ValueError):
            history_ja.compare(self.root, ["e1", "e3"])
        for file, change in [
            ("aligned", lambda data: data[0].update(ja="別の文です。")),
            ("aligned", lambda data: data[0].update(zh="新原文。")),
            ("aligned", lambda data: data[0].update(ruby=[{"base": "すぐ", "reading": "すぐ"}])),
            ("score", lambda data: data.update(manual_sha256="other")),
            ("score", lambda data: data.update(A=0)),
            ("score", lambda data: data["items"]["A1"].update(N=3)),
        ]:
            path = self.root / "versions" / "e2" / f"{file}.json"
            data = json.loads(path.read_text())
            change(data)
            write(path, data)
            with self.assertRaises(ValueError):
                history_ja.compare(self.root, NAMES)
            self.build()

    def test_joint_and_paragraph_locations_and_overlap(self):
        ledger = self.ledger()
        for unit, item, quote in [("P2", "R6", "ください"), ("J1", "R5", "すぐです")]:
            c = {
                "key": unit,
                "item": item,
                "unit": unit,
                "refs": [],
                "reason": "另行核实衔接与文体",
                "versions": {"e1": ["L", quote], "e2": ["-", "立って"], "e3": ["-", "立って"]},
            }
            ledger["cases"].append(c)
        ledger["cases"].append(dict(ledger["cases"][0], key="another", refs=[]))
        result = history_ja.compare(self.root, NAMES, ledger)
        self.assertEqual(result["paired"]["e1"]["counts"]["A"]["L"], 1)
        self.assertEqual(result["paired"]["e1"]["counts"]["R"]["L"], 2)
        self.assertEqual(result["cases"][3]["zh"], "稍等。 → 坐。")

    def previous_round(self):
        # e2 has two independently reported items and one shared, previously missed issue.
        ledger = history_ja.compare(self.root, NAMES[:2], template=True)
        first, second = ledger["cases"]
        first.update(reason="前两版同样偏离。")
        first["versions"]["e1"] = ["L", "すぐです"]
        second.update(reason="第二版选错动作。")
        second["versions"]["e1"] = ["-", "座って"]
        ledger["cases"].append(dict(key="B01", unit="P1.1", item="R2", refs=[],
                                    reason="未说明什么事情很快。",
                                    versions={"e1": ["L", "すぐ"], "e2": ["L", "すぐ"]}))
        return history_ja.compare(self.root, NAMES[:2], ledger)

    def continued_ledger(self, prior):
        ledger = history_ja.compare(self.root, NAMES[1:], template=True, prior_history=prior)
        first, second, extra, current = ledger["cases"]
        self.assertEqual([r["prior_key"] for r in ledger["cases"][:3]], ["K01", "K02", "B01"])
        self.assertEqual([r["refs"] for r in ledger["cases"]], [["e2:1"], ["e2:2"], [], ["e3:1"]])
        first.update(reason="第三版恢复指令。")
        first["versions"]["e3"] = ["-", "お待ちください"]
        second.update(reason="原文是坐，两版都是站。")
        second["versions"]["e3"] = ["L", "立って"]
        second["refs"] += current["refs"]
        ledger["cases"].pop()
        extra.update(reason="末版直接指出请对方等待。")
        extra["versions"]["e3"] = ["-", "お待ちください"]
        return ledger

    def test_prior_carries_missed_issue_and_permits_rejection_and_new_finding(self):
        prior = self.previous_round()
        ledger = self.continued_ledger(prior)
        result = history_ja.compare(self.root, NAMES[1:], ledger, prior_history=prior)
        self.assertEqual(result["paired"]["e2"], prior["paired"]["e2"])
        self.assertEqual(result["cases"][2]["status"]["e3"], "已修复")
        ledger["cases"][2]["versions"]["e2"][0] = "-"
        ledger["cases"][2]["reason"] = "原意见与第一项同因，避免重复计分。"
        ledger["cases"].append(dict(key="new", unit="P1.1", item="R3", refs=[],
                                    reason="另查出第三版的一处表达问题。",
                                    versions={"e2": ["-", "すぐ"], "e3": ["L", "お待ち"]}))
        result = history_ja.compare(self.root, NAMES[1:], ledger, prior_history=prior)
        self.assertEqual(result["cases"][2]["status"]["e2"], "复核排除")
        self.assertEqual(result["cases"][3]["status"]["e3"], "新增")
        self.assertEqual(result["paired"]["e2"]["R"], 50)

    def test_prior_is_bound_to_issue_and_baseline(self):
        prior = self.previous_round()
        ledger = self.continued_ledger(prior)
        with self.assertRaises(ValueError):
            history_ja.compare(self.root, NAMES[1:], ledger)
        for change in [
            lambda d: d["cases"].pop(),
            lambda d: d.pop("prior_history_sha256"),
            lambda d: d["cases"][2].update(prior_reason="替换原结论"),
            lambda d: d["cases"][2].update(prior_key="K01"),
            lambda d: d["cases"][2].update(item="R1"),
            lambda d: d["cases"][2]["versions"].update(e2=["L", "です"]),
            lambda d: d["cases"][2].update(unit="P2.1"),
        ]:
            broken = deepcopy(ledger)
            change(broken)
            with self.assertRaises(ValueError):
                history_ja.compare(self.root, NAMES[1:], broken, prior_history=prior)
        for change in [
            lambda d: d["cases"].pop(),
            lambda d: d["reports"].update(e2="other"),
            lambda d: d["paired"]["e2"].update(A=0),
            lambda d: d.pop("paired"),
            lambda d: d["targets"].update(e2="other"),
        ]:
            broken = deepcopy(prior)
            change(broken)
            with self.assertRaises(ValueError):
                history_ja.compare(self.root, NAMES[1:], template=True, prior_history=broken)

    def reviewed(self):
        prior = self.previous_round()
        ledger = self.continued_ledger(prior)
        ledger["adjudicator"] = "independent-session"
        extra = ledger["cases"][2]
        extra["versions"]["e2"][0] = "P"
        extra["versions"]["e3"][0] = "U"
        extra["reason"] = "基线有上下文支持，第三版语境待确认。"
        for c in ledger["cases"]:
            c["review"] = dict(source="匿名审议 " + c["unit"], impact="复述与意图有出入",
                               counterevidence="结合上句可定位指代", reason=c["reason"],
                               decision=c["versions"]["e3"][0])
        extra["review"]["critical"] = True
        return prior, ledger

    def test_rejudged_baseline_preserves_frozen_score_and_pending_is_provisional(self):
        prior, ledger = self.reviewed()
        snapshot = deepcopy(prior)
        result = history_ja.compare(self.root, NAMES[1:], ledger, prior_history=prior)
        self.assertEqual(prior, snapshot)
        self.assertEqual(result["frozen_baseline"]["e2"], prior["paired"]["e2"])
        self.assertEqual(result["frozen_baseline"]["e2"]["R"], 48)
        base, current = result["paired"].values()
        self.assertEqual(base["items"]["R2"]["P"], 1)
        self.assertEqual(current["items"]["R2"]["U"], 1)
        self.assertFalse(base["provisional"])
        self.assertTrue(current["provisional"])
        self.assertEqual((base["R"], current["R"]), (50, 50))
        self.assertEqual(current["counts"]["R"], dict(L=0, M=0, S=0))
        self.assertEqual(current["critical_pending"], ["K03"])
        self.assertEqual(result["cases"][2]["status"], {"e2": "表达偏好", "e3": "关键待确认"})
        ledger["cases"][2]["review"]["critical"] = False
        current = history_ja.compare(self.root, NAMES[1:], ledger, prior_history=prior)["paired"]["e3"]
        self.assertTrue(current["provisional"])
        self.assertEqual(current["critical_pending"], [])

    def test_adjudication_needs_current_evidence_per_root(self):
        prior, ledger = self.reviewed()
        for change in [
            lambda d: d.pop("adjudicator"),
            lambda d: d.update(adjudicator=" "),
            lambda d: d["cases"][0].pop("review"),
            lambda d: d["cases"][1]["review"].update(source=""),
            lambda d: d["cases"][1]["review"].update(decision="P"),
            lambda d: d["cases"][2]["review"].pop("critical"),
            lambda d: d["cases"][2]["review"].update(critical="no"),
            lambda d: d["cases"][2]["review"].update(impact=" "),
            lambda d: d["cases"][2]["review"].pop("counterevidence"),
            lambda d: d["cases"][2]["review"].pop("reason"),
        ]:
            broken = deepcopy(ledger)
            change(broken)
            with self.assertRaises(ValueError):
                history_ja.compare(self.root, NAMES[1:], broken, prior_history=prior)

    def test_pending_carries_forward_and_requires_a_fresh_review_session(self):
        prior, ledger = self.reviewed()
        # Build a two-edition record that contains a non-scoring question.
        old = history_ja.compare(self.root, NAMES[:2], template=True)
        old["adjudicator"] = ledger["adjudicator"]
        old["cases"] = [{k: c[k] for k in ("key", "unit", "item", "refs", "versions", "reason")}
                        for c in prior["cases"]]
        for c, fresh in zip(old["cases"], ledger["cases"]):
            c["review"] = dict(fresh["review"], decision=c["versions"]["e2"][0])
        old["cases"][2]["versions"]["e2"][0] = "U"
        old["cases"][2]["review"]["decision"] = "U"
        prior = history_ja.compare(self.root, NAMES[:2], old)
        ledger = self.continued_ledger(prior)
        self.assertEqual(ledger["cases"][2]["versions"]["e2"][0], "U")
        self.assertNotIn("review", ledger["cases"][2])
        with self.assertRaisesRegex(ValueError, "接续已独立复核"):
            history_ja.compare(self.root, NAMES[1:], ledger, prior_history=prior)
        for c in ledger["cases"]:
            c["review"] = dict(source="新会话", impact="复查所指", counterevidence="上句有交代",
                               decision=c["versions"]["e3"][0], reason=c["reason"])
        ledger["adjudicator"] = old["adjudicator"]
        with self.assertRaisesRegex(ValueError, "另开会话"):
            history_ja.compare(self.root, NAMES[1:], ledger, prior_history=prior)
        ledger["adjudicator"] = "new-session"
        result = history_ja.compare(self.root, NAMES[1:], ledger, prior_history=prior)
        self.assertFalse(result["paired"]["e3"]["provisional"])
        self.assertEqual(result["frozen_baseline"]["e2"]["critical_pending"], ["B01"])


if __name__ == "__main__":
    unittest.main()
