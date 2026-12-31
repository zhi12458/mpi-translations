"""Verify a task-specific accuracy requirement and blind comprehension separately."""
import argparse
import json
from pathlib import Path

from official import encode, load, sha


def check_plan(plan, baseline_rows, outcomes):
    """Keep predeclared questions and criteria outside the reader prompts."""
    questions = [{"id": r["id"], "question": r["question"]} for r in outcomes["rows"]]
    if plan["source"] != sha(encode(baseline_rows)) or plan["questions"] != sha(encode(questions)):
        raise ValueError("Baseline or questions differ from registered reading plan")
    expected = plan["all_criteria"]
    if not expected or set(expected) != {r["id"] for r in questions}:
        raise ValueError("Reading plan must cover every question")
    for row in outcomes["rows"]:
        dimensions = row["dimensions"]
        seen = {d["name"]: d["expected"] for d in dimensions}
        if not seen or len(seen) != len(dimensions) or seen != expected[row["id"]]:
            raise ValueError("Changed comprehension criteria: " + row["id"])


def check_findings(history, version, required):
    """Look up registered source-unit/rubric pairs, even if a reviewer found no defect."""
    if not history.get("adjudicator") or not isinstance(required, dict) or not required:
        raise ValueError("Register specific findings and obtain independent review")
    result = {}
    for key, question in required.items():
        cases = [c for c in history["cases"] if f'{c["unit"]}/{c["item"]}' == key]
        if not cases or not isinstance(question, str) or not question.strip():
            raise ValueError("Missing registered assessment: " + key)
        decisions = {c["key"]: c["versions"][version][0] for c in cases}
        result[key] = dict(question=question, decisions=decisions,
                           clear=all(d in ("-", "P") for d in decisions.values()))
    return result


def pending_units(reports):
    """Preserve unscored uncertainties when assembling the fresh adjudication queue."""
    result = {}
    for name, report in reports.items():
        for issue in report["issues"]:
            if issue["severity"] == "U":
                key = f'{issue["unit"]}/{issue["item"]}'
                result.setdefault(key, []).append(f'{name} {issue["root"]} {issue["reason"]}')
    return {key: "\n".join(notes) for key, notes in result.items()}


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
    if "findings" in goals:
        report["findings"] = check_findings(history, version, goals["findings"])
        report["findings_clear"] = all(r["clear"] for r in report["findings"].values())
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


def check_scenarios(folder, goals, history):
    """Use separate evidence for the registered supplement, including any earlier risks."""
    from scenarios import evaluate, track

    plan = load(folder / "scenario-plan.json")
    baseline = goals["baseline"]
    if sha(encode(plan)) != goals["scenario_sha256"] or plan["baseline"] != baseline:
        raise ValueError("Supplementary plan or baseline changed")
    replays = {}
    if not plan.get("sessions") or baseline == folder.name:
        raise ValueError("Require two distinct editions and at least one session")
    for name in (baseline, folder.name):
        work = folder / "scenarios" / name
        rows = load(folder.parent / name / "target.json")
        selected = {r["id"] for r in rows}
        if any(not set(session["paragraphs"]) <= selected for session in plan["sessions"].values()):
            raise ValueError("Supplementary evidence changed for " + name + " (missing paragraph)")
        score = evaluate(plan, load(work / "answers.json"), load(work / "judgments.json"),
                         target_sha256=sha(encode(rows)))
        if load(work / "result.json") != score:
            raise ValueError("Supplementary evidence changed for " + name)
        replays[name] = score
    current = replays[folder.name]
    summary = dict(scenarios={k: {f: x[f] for f in ("passed", "total", "failed", "sessions")}
                              for k, x in replays.items()}, scenarios_met=current["overall"])
    if plan.get("risks"):
        prior = folder.parent / baseline
        review = prior / "reader-review.json"
        tracing = track(plan, current, load(prior / "history.json"), history,
                        load(folder / "scenario-decisions.json"), load(review)["rows"] if review.exists() else [])
        if tracing != load(folder / "scenario-tracking.json"):
            raise ValueError("Supplementary risk decisions changed")
        summary.update(risks_met=tracing["overall"], open_risks=tracing["open"],
                       pending_risks=tracing["pending"])
    return summary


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
    outcomes = check_outcomes(root, version)
    result = assess(goals, version, history, outcomes,
                    score_hash=score["target_sha256"], rows_hash=sha(encode(rows)))
    if "reading_plan_sha256" in goals:
        plan = load(folder / "reading-plan.json")
        if sha(encode(plan)) != goals["reading_plan_sha256"]:
            raise ValueError("Registered reading plan changed")
        check_plan(plan, load(folder.parent / prior / "target.json"), outcomes)
        result["reading_plan_sha256"] = goals["reading_plan_sha256"]
        result["questions_passed"] = sum(r["passed"] for r in outcomes["rows"])
        result["questions_total"] = len(outcomes["rows"])
    if "findings" in goals:
        reports = {name: load(folder.parent / name / "score.json") for name in history["targets"]}
        pending = pending_units(reports)
        if pending:
            result["uncertainties"] = check_findings(history, version, pending)
            result["uncertainties_clear"] = all(r["clear"] for r in result["uncertainties"].values())
    if "groups" in goals:
        from recall_metrics import build

        metrics = build(check_outcomes(root, prior), outcomes, goals["groups"])
        result["groups"] = metrics["groups"]
        result["comprehension"] = metrics["total"]
    if goals.get("review_major"):
        from reader_review import verify as verify_major

        review = verify_major(root, version)
        result["reader_review_passed"] = review["passed"]
        result["major_review_count"] = len(review["rows"])
        result["reader_review_sha256"] = sha(encode(review))
    if "scenario_sha256" in goals:
        result.update(check_scenarios(folder, goals, history))
    return result


def meets_requirements(result):
    return (result["accuracy_met"] and result["focus_met"]
            and result.get("reader_review_passed", True)
            and result.get("scenarios_met", True) and result.get("risks_met", True)
            and result.get("findings_clear", True)
            and result.get("uncertainties_clear", True)
            and ("reading_plan_sha256" not in result or result["all_reading_checks_met"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("version")
    args = parser.parse_args()
    result = verify(args.root, args.version)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not meets_requirements(result):
        raise SystemExit(1)
