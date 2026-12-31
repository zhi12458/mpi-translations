"""Compare matching blind-read questions, keeping comprehension separate from acceptance."""

import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from official import load
from reader_outcomes import READERS, STATUSES, check_outcomes, required, same_questions


def _summary(rows):
    def counts(side):
        readers = {}
        for reader in READERS:
            statuses = Counter(d[reader] for row in rows for d in row[side]["dimensions"].values())
            readers[reader] = {s: statuses[s] for s in STATUSES}
        return dict(answers_resolved=sum(row[side]["answers_resolved"] for row in rows),
                    questions_passed=sum(row[side]["passed"] for row in rows),
                    readers=readers)

    before, after = counts("before"), counts("after")
    change = {k: after[k] - before[k] for k in ("answers_resolved", "questions_passed")}
    change["readers"] = {
        r: {s: after["readers"][r][s] - before["readers"][r][s] for s in STATUSES}
        for r in READERS
    }
    return dict(questions=len(rows), dimensions=sum(len(r["before"]["dimensions"]) for r in rows),
                before=before, after=after, change=change)


def build(before, after, groups):
    """Use check_outcomes results. Every question belongs to exactly one named group."""
    report = same_questions(before, after)
    rows = report["rows"]
    ids = [row["id"] for row in rows]
    if "additional" in report or len(ids) != len(set(ids)):
        raise ValueError("Both editions must have the same questions with unique IDs")
    if not isinstance(groups, dict) or not groups:
        raise ValueError("Provide named groups of question IDs")
    owner = {}
    for name, keys in groups.items():
        if (not isinstance(name, str) or not name.strip() or not isinstance(keys, list) or not keys
                or not all(isinstance(k, str) for k in keys)):
            raise ValueError("Each group needs a name and a nonempty list of IDs")
        if keys != [k for k in ids if k in keys] or owner.keys() & set(keys):
            raise ValueError(f"Unknown, repeated or out-of-order question in group {name}")
        owner.update(dict.fromkeys(keys, name))
    if missing := set(ids) - owner.keys():
        raise ValueError("Ungrouped questions: " + ", ".join(sorted(missing)))

    for row, old, new in zip(rows, before["rows"], after["rows"], strict=True):
        row["group"] = owner[row["id"]]
        if list(row["before"]["dimensions"]) != list(row["after"]["dimensions"]):
            raise ValueError("Dimension order changed for " + row["id"])
        row["criteria"] = {d["name"]: d["expected"] for d in old["dimensions"]}
        for side, source in (("before", old), ("after", new)):
            row[side]["reasons"] = {
                d["name"]: {r: d[r]["reason"] for r in READERS} for d in source["dimensions"]
            }
            row[side]["major"] = [i for i in source["issues"] if i["severity"] == "major"]
        row["changed_dimensions"] = {
            key: changed for key, statuses in row["before"]["dimensions"].items()
            if (changed := [r for r in READERS if statuses[r] != row["after"]["dimensions"][key][r]])
        }
        row["change"] = {
            k: int(row["after"][k]) - int(row["before"][k]) for k in ("answers_resolved", "passed")
        }
    report["total"] = _summary(rows)
    report["groups"] = {name: _summary([row for row in rows if row["group"] == name])
                        for name in groups}
    return report


def blind_tasks(editions, criteria, seed):
    """Mask two verified sets of original answers. Only send tests, never the key."""
    if len(editions) != 2 or not criteria:
        raise ValueError("Use two editions and the registered criteria")
    questions = {}
    answers = {pid: defaultdict(list) for pid in criteria}
    for version, data in editions.items():
        rows = data["rows"]
        ids = [row["id"] for row in rows]
        if len(set(ids)) != len(ids) or set(ids) != set(criteria):
            raise ValueError("Missing, duplicate or additional recall question")
        current = {row["id"]: row["question"] for row in rows}
        if questions and list(questions.items()) != list(current.items()):
            raise ValueError("Question order or text changed")
        questions = current
        for row in rows:
            for role in READERS:
                if not row[role].strip():
                    raise ValueError("Empty answer")
                answers[row["id"]][row[role]].append([version, role])
    key, tests = {}, []
    for pid, question in questions.items():
        if not criteria[pid]:
            raise ValueError("No dimensions for " + pid)
        texts = list(answers[pid])
        random.Random(seed + pid).shuffle(texts)
        options = {chr(65 + i): text for i, text in enumerate(texts)}
        key[pid] = {code: answers[pid][text] for code, text in options.items()}
        tests.append(dict(pid=pid, question=question, criteria=criteria[pid], responses=options))
    return key, tests


def _judgment(item, answer):
    """Explicit contradictions need a quote. Silence is never a contradiction."""
    if set(item) != {"support", "counter", "gap", "reason"} or not all(
            isinstance(x, str) for x in item.values()):
        raise ValueError("Explain support, counterevidence and missing evidence separately")
    required(item, "reason")
    support, counter, gap = (item[k] for k in ("support", "counter", "gap"))
    if any(s and not s.strip() for s in (support, counter, gap)):
        raise ValueError("Use empty strings for unused evidence fields")
    if support not in answer or counter not in answer:
        raise ValueError("Evidence must be verbatim from this answer")
    if counter:
        return "misread"
    if not support and not gap:
        raise ValueError("Missing both support and reason for insufficient evidence")
    if not support:
        return "untested"
    return "partial" if gap else "resolved"


def blind_results(key, tests, verdict):
    """Decode only after review. A duplicate answer receives exactly one decision."""
    results = defaultdict(list)
    for test, row in zip(tests, verdict["tests"], strict=True):
        pid = test["pid"]
        if pid != row["pid"] or set(row["options"]) != set(test["responses"]):
            raise ValueError("Question or answer codes changed for " + pid)
        for code, answer in test["responses"].items():
            judgments = row["options"][code]
            if set(judgments) != set(test["criteria"]):
                raise ValueError("Missing or additional dimensions for " + pid)
            for name, expected in test["criteria"].items():
                item = judgments[name]
                try:
                    level = _judgment(item, answer)
                except ValueError as exc:
                    raise ValueError(f"{pid} {code} {name}: {exc}") from exc
                for version, role in key[pid][code]:
                    results[version].append(dict(id=pid, role=role, name=name, level=level,
                                                 expected=expected, answer=answer, **item))
    return dict(results)


def audit_answers(outcomes, results, groups):
    """Preserve formal decisions, including free feedback, alongside answer-only evidence."""
    if len(outcomes) != 2 or set(outcomes) != set(results):
        raise ValueError("Different editions in official and blind review")
    before, after = outcomes
    official = build(outcomes[before], outcomes[after], groups)
    by_version = {}
    for version in outcomes:
        index = {(i["id"], i["role"], i["name"]): i for i in results[version]}
        if len(index) != len(results[version]):
            raise ValueError("Repeated blind result")
        by_version[version] = index
    rows, disagreements, regressions = [], [], []
    for position, row in enumerate(official["rows"]):
        pid = row["id"]
        checks = []
        for n, (name, expected) in enumerate(row["criteria"].items()):
            for role in READERS:
                evidence, resolved = {}, {}
                for version in outcomes:
                    item = by_version[version].pop((pid, role, name), None)
                    if item is None or item["expected"] != expected:
                        raise ValueError("Missing or changed blind criterion for " + pid)
                    judgment = {k: item[k] for k in ("support", "counter", "gap", "reason")}
                    if _judgment(judgment, item["answer"]) != item["level"]:
                        raise ValueError("Blind result changed for " + pid)
                    original = outcomes[version]["rows"][position]["dimensions"][n][role]
                    if required(original, "quote") not in item["answer"]:
                        raise ValueError("Official and blinded answer differ for " + pid)
                    level = original["status"]
                    evidence[version] = dict(official=original, blind=item)
                    resolved[version] = dict(official=level == "resolved", blind=item["level"] == "resolved")
                    if level != item["level"]:
                        disagreements.append(dict(version=version, id=pid, role=role, name=name))
                lost = [mode for mode in ("official", "blind")
                        if resolved[before][mode] and not resolved[after][mode]]
                if lost:
                    regressions.append(dict(id=pid, name=name, role=role, modes=lost))
                checks.append(dict(name=name, role=role, evidence=evidence))
        status = {}
        for version, side in ((before, "before"), (after, "after")):
            status[version] = dict(blind_resolved=all(c["evidence"][version]["blind"]["level"]
                                                      == "resolved" for c in checks),
                                   answers_resolved=row[side]["answers_resolved"],
                                   passed=row[side]["passed"], major=row[side]["major"])
        rows.append(dict(id=pid, group=row["group"], question=row["question"], checks=checks,
                         status=status, lost_pass=status[before]["passed"] and not status[after]["passed"]))
    if any(by_version.values()):
        raise ValueError("Additional answer outside formal criteria")
    counts = {v: {k: sum(row["status"][v][k] for row in rows)
                  for k in ("blind_resolved", "answers_resolved", "passed")} for v in outcomes}
    return dict(counts=counts, disagreements=disagreements, regressions=regressions, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--groups", type=Path, required=True, help="JSON with named lists of question IDs")
    args = parser.parse_args()
    try:
        result = build(check_outcomes(args.root, args.before), check_outcomes(args.root, args.after),
                       load(args.groups))
    except (KeyError, OSError, ValueError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
