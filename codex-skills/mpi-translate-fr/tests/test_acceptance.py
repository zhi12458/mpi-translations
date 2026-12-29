"""Declared synthetic annotations exercise the V2 rules. They do not rate any translator."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scoring import make_scope, score

# Expected A/R/T, admission to reading, synthetic counts of confirmed minor issues.
CUTS = [
    ((40, 40, 80, True), {"A1": 2, "A2": 2, "A4": 1, "R1": 2, "R2": 2, "R3": 1}),
    ((48, 34, 82, True), {"A1": 1, "R1": 3, "R2": 3, "R3": 2}),
    ((39, 45, 84, False), {"A1": 3, "A2": 2, "A3": 1, "R1": 2, "R6": 1}),
    ((42, 37, 79, False), {"A1": 2, "A2": 2, "R1": 3, "R2": 3, "R6": 1}),
]
# Deliberately flawed, constructed fragments. Labels are inputs from a mock bilingual reviewer.
HISTORY = [
    ("双方都受益。", "L’un en bénéficie autant que l’autre.", "autant que", "A5", "M",
     "中文只说双方受益，法文补出了程度相同。即使读者给满分也须回查。", "去除等量关系。"),
    ("文中提到种子赖耶。", "Il est question d’un lieu de stockage des graines.", "lieu de stockage", "A2", "U",
     "原文未直接出现储藏处，义项和解释范围待查。", "核对语境、V3 与原典，交法义审校人。"),
    ("菩提心的功德与力量最为殊胜。", "Les enseignements sont les plus éminents.", "Les enseignements", "A1", "S",
     "中文比较菩提心的功德与力量，法文改成诸教法。", "还原比较主体和范围。"),
    ("这里把甲比作瀑流。", "Ici, B est comparé à un torrent.", "B", "A1", "S",
     "模拟比喻，中文以甲为主体，法文换成乙。", "恢复所指，原典异读须分别留证。"),
    ("此处说亲因缘。", "Il s’agit de la cause directe (samanantarapratyaya).", "samanantarapratyaya", "A3", "M",
     "单查附注，模拟的梵名对应等无间缘，不能由主译名可用推断附注也可用。", "撤掉未经查证的附注，主译名另核。"),
    ("雨停了。", "La pluie a cessé.", "a cessé", "R3", "P",
     "也可用 s’est arrêtée，未见误义或阅读障碍。", "保留原句。"),
]


def base(rows):
    scope = make_scope(rows)
    return dict(rows=rows, scope_sha256=scope["scope_sha256"], target_sha256=scope["target_sha256"],
                coverage=scope["paragraphs"], materials_complete=True, accuracy_assessable=True, issues=[])


def cases():
    rows = [{"id": f"P{i}", "zh": f"第{i}项。", "fr": f"Point {i}."} for i in range(1, 5)]
    data = base(rows)
    for expected, counts in CUTS:
        issues = [dict(root=f"{k}-{i}", item=k, unit=f"P{i}" + ("" if k == "R6" else ".1"),
                       severity="L", level=2, fr_quote=f"Point {i}.", required=False,
                       reason="边界回归用合成轻微偏差", suggestion="仅演练计数")
                  for k, n in counts.items() for i in range(1, n+1)]
        result = score({**data, "previous": score(data), "issues": issues})
        actual = tuple(result[key] for key in ("A", "R", "T", "eligible"))
        yield {"expected": expected, "actual": actual, "counts": counts, "blockers": result["blockers"],
               "R35_observation": result["R35_observation"]}


def historical():
    for i, (zh, fr, quote, item, severity, reason, suggestion) in enumerate(HISTORY, 1):
        data = base([{"id": "P1", "zh": zh, "fr": fr}])
        issue = dict(root=f"H{i}", item=item, unit="P1.1", severity=severity, level=2, fr_quote=quote,
                     required=severity != "P", reason=reason, suggestion=suggestion)
        result = score({**data, "previous": score(data), "issues": [issue]})
        yield {"annotation": result["issues"][0], "fr": fr, "count": result["items"][item][severity],
               "has_deduction": result["T"] < 100, "provisional": result["provisional"],
               "pending": result["required_roots"], "eligible": result["eligible"]}


class AcceptanceTests(unittest.TestCase):
    def test_all_four_planned_examples(self):
        for row in cases():
            self.assertEqual(row["actual"], row["expected"])
            self.assertEqual(row["R35_observation"], row["expected"][1] >= 35)

    def test_historical_findings_separate_from_model_evaluation(self):
        for row in historical():
            tag = row["annotation"]["severity"]
            self.assertEqual(row["count"], 1)
            self.assertEqual(row["has_deduction"], tag not in ("P", "U"))
            self.assertEqual(row["provisional"], tag == "U")
            self.assertEqual(bool(row["pending"]), tag != "P")
            self.assertEqual(row["eligible"], tag == "P")


if __name__ == "__main__":
    print(json.dumps({"description": "离线模拟标注，不用于模型评分", "cutoffs": list(cases()),
                      "history": list(historical())}, ensure_ascii=False, indent=2))
