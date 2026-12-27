"""Verify per-reader comprehension decisions against the two archived blind reads."""

import argparse
import json
from pathlib import Path

from official import encode, load, sha
from stages import check_recall

READERS = ("sakana", "gpt-dharma")
STATUSES = ("resolved", "partial", "misread", "contradicted", "untested")
ACTIONS = ("retain", "revise", "note", "defer")


def evidence(root, version):
    """Reuse the original prompt, edition, coverage and receipt checks. Never call a model."""
    recall = check_recall(root, version)
    issues = []
    for reader in READERS:
        doc = load(root / "versions" / version / f"{reader}.json")
        for issue in doc["result"]["issues"]:
            if issue.get("severity") not in ("preference", "minor", "major"):
                raise ValueError(f"Unknown issue severity: {reader} {issue['id']}")
            issues.append(dict(issue, reader=reader, paragraph=doc["mapping"][issue["id"]]))
    return {**recall, "issues": issues}


def template(data):
    rows = []
    for item in data["rows"]:
        dimension = {"name": "", "expected": ""}
        for reader in READERS:
            dimension[reader] = {"status": "", "quote": item[reader], "reason": ""}
        rows.append({
            "id": item["id"],
            "question": item["question"],
            "issues": [i for i in data["issues"] if i["paragraph"] == item["id"]],
            "action": "",
            "dimensions": [dimension],
        })
    return {
        "target_sha256": data["target_sha256"],
        "evidence_sha256": sha(encode(data)),
        "rows": rows,
    }


def required(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing reader judgment field: " + key)
    return value.strip()


def evaluate(data, judgments):
    expected = template(data)
    for key in ("target_sha256", "evidence_sha256"):
        if judgments.get(key) != expected[key]:
            raise ValueError("Reader judgments are stale: " + key)
    rows = judgments.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) != len(data["rows"]):
        raise ValueError("Cover all recall questions in order")
    major = [i for i in data["issues"] if i["severity"] == "major"]
    results = []
    for row, source, original in zip(rows, data["rows"], expected["rows"], strict=True):
        key = source["id"]
        if any(row.get(k) != original[k] for k in ("id", "question", "issues")):
            raise ValueError(f"{key}: question or reader feedback changed")
        if row.get("action") not in ACTIONS:
            raise ValueError(f"{key}: invalid editorial action")
        if not isinstance(row.get("dimensions"), list) or not row["dimensions"]:
            raise ValueError(f"{key}: add at least one comprehension dimension")
        names = set()
        dimensions = []
        for dimension in row["dimensions"]:
            name = required(dimension, "name")
            if name in names:
                raise ValueError(f"{key}: duplicate dimension {name}")
            names.add(name)
            item = {"name": name, "expected": required(dimension, "expected")}
            for reader in READERS:
                view = dimension.get(reader)
                if not isinstance(view, dict) or view.get("status") not in STATUSES:
                    raise ValueError(f"{key} {name}: missing or invalid status for {reader}")
                quote = required(view, "quote")
                if quote not in source[reader]:
                    raise ValueError(f"{key} {name}: quote not in {reader} answer")
                item[reader] = dict(status=view["status"], quote=quote, reason=required(view, "reason"))
            item["passed"] = all(item[r]["status"] == "resolved" for r in READERS)
            dimensions.append(item)
        clear = all(d["passed"] for d in dimensions) and not any(i["paragraph"] == key for i in major)
        results.append(dict(original, action=row["action"], dimensions=dimensions, passed=clear))
    return dict(expected, rows=results, major=major,
                passed=not major and all(row["passed"] for row in results))


def check_outcomes(root, version):
    data = evidence(root, version)
    return evaluate(data, load(root / "versions" / version / "reader-judgments.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("version")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--template", action="store_true")
    mode.add_argument("--require-pass", action="store_true")
    args = parser.parse_args()
    try:
        result = (template(evidence(args.root, args.version)) if args.template
                  else check_outcomes(args.root, args.version))
    except (KeyError, OSError, ValueError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.require_pass and not result["passed"]:
        raise SystemExit(1)
