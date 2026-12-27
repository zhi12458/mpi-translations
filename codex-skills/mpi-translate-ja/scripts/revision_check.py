"""Verify a task-specific accuracy requirement and blind comprehension separately."""
import argparse
import json
from pathlib import Path

from official import encode, load, sha


def assess(goals, version, history, outcomes, *, score_hash, rows_hash):
    baseline = goals["baseline"]
    if (list(history["targets"]) != [baseline, *goals.get("intermediate", []), version]
            or history["targets"][version] != score_hash
            or outcomes["target_sha256"] != rows_hash):
        raise ValueError("Different baseline or target in scoring and reader evidence")
    floor = goals["min_accuracy"]
    target = goals.get("reading_target")
    if type(floor) not in (float, int) or not 0 <= floor <= 50:
        raise ValueError("Invalid accuracy minimum")
    if target is not None and (type(target) not in (float, int) or not 0 <= target <= 50):
        raise ValueError("Invalid reading target")
    report = {"target_sha256": score_hash, "reader_rows_sha256": rows_hash,
              "baseline": baseline, "version": version}
    for mode in ("historical", "paired"):
        previous, current = (history[mode][k] for k in (baseline, version))
        report[mode] = {
            "scores": {k: {"before": previous[k], "after": current[k],
                           "change": round(current[k] - previous[k], 1)} for k in ("A", "R", "T")},
            "accuracy_met": not current["provisional"] and current["A"] >= floor,
            "reading_target_met": None if target is None else current["R"] >= target,
        }
    report["accuracy_met"] = all(report[k]["accuracy_met"] for k in ("historical", "paired"))
    rows = {r["id"]: r for r in outcomes["rows"]}
    checks = {}
    for key, required in goals["checks"].items():
        if key not in rows or not required:
            raise ValueError("No test for " + key)
        seen = {d["name"]: d["expected"] for d in rows[key]["dimensions"]}
        if any(seen.get(name) != expected for name, expected in required.items()):
            raise ValueError("Changed or missing comprehension criterion: " + key)
        checks[key] = rows[key]["passed"]
    if not checks:
        raise ValueError("No comprehension criteria")
    report.update(checks=checks, focus_met=all(checks.values()),
                  all_reading_checks_met=outcomes["passed"], major=outcomes["major"])
    return report


def verify(root, version):
    from history_ja import compare
    from reader_outcomes import check_outcomes
    from workflow import checked_score

    folder = root / "versions" / version
    goals = load(folder / "review-goals.json")
    prior = goals["baseline"]
    rows = load(folder / "target.json")
    score = checked_score(root, version, rows)
    path = folder.parent / prior / "history.json"
    history = compare(root, [prior, *goals.get("intermediate", []), version], load(folder / "ledger.json"),
                      prior_history=load(path) if path.exists() else None)
    if history != load(folder / "history.json"):
        raise ValueError("History changed since comparison")
    return assess(goals, version, history, check_outcomes(root, version),
                  score_hash=score["target_sha256"], rows_hash=sha(encode(rows)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("version")
    args = parser.parse_args()
    result = verify(args.root, args.version)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["accuracy_met"] or not result["focus_met"]:
        raise SystemExit(1)
