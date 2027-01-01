"""Close a scoring round, verify evidence, and assemble the local delivery files."""

import argparse
from pathlib import Path

import scoring
from note_check import check_notes
from official import encode, load, save, sha
from prepare import task_mode
from stages import checked_target, topic, validate_review
from workflow import (
    checked_score,
    check_writing,
    comparison_input,
    difference_rows,
    score_evidence,
    score_rows,
)


def get_raw(folder):
    output = folder / "output.json"
    r = load(folder / "receipt.json")
    if r["status"] != "complete" or sha(output.read_bytes()) != r["output_sha256"]:
        raise ValueError("Unverified role: " + str(folder))
    name, key = (
        ("request.json", "request_sha256")
        if "request_sha256" in r
        else ("prompt.txt", "prompt_sha256")
    )
    if sha((folder / name).read_bytes()) != r[key]:
        raise ValueError("Unverified role input: " + str(folder))
    return load(output)


def check_reviews(root, folder, rows, readers=False, previous=None):
    digest = sha(encode(rows))
    asked = False
    roles = ["ds-check", "ds-back", "gpt-back"] + (["sakana", "gpt-dharma"] if readers else [])
    for role in roles:
        doc = load(folder / (role + ".json"))
        if doc["target_sha256"] != digest:
            raise ValueError("Wrong reviewed version " + role)
        path = root / "calls" / doc["request_dir"] if "request_dir" in doc else folder / role
        if doc["result"] != get_raw(path):
            raise ValueError("Wrong response " + role)
        ids = list(doc["mapping"].values())
        selected = [x for x in rows if x["id"] in ids]
        if ids != [x["id"] for x in selected] or ("back" not in role and selected != rows):
            raise ValueError("Incomplete " + role)
        expected = topic(selected, doc["role"])
        prompt = (
            load(path / "request.json")["messages"][0]["content"]
            if "request_dir" in doc
            else (path / "prompt.txt").read_text(encoding="utf-8")
        )
        if not prompt.endswith(("}", "]")) or encode(expected).decode() not in prompt:
            raise ValueError("Input mismatches reviewed edition " + role)
        if role in ("sakana", "gpt-dharma"):
            import json

            asked |= "questions" in json.loads(prompt.splitlines()[-1])
        validate_review(doc["result"], doc["role"], list(doc["mapping"]))
    if asked:
        from stages import check_recall

        check_recall(root, folder.name)
    data, past = comparison_input(root, folder.name, previous)
    adjudication = get_raw(folder / "gpt-compare")
    if not (folder / "gpt-compare/prompt.txt").read_bytes().endswith(encode(data)):
        raise ValueError("Comparison does not match the reviewed inputs")
    diffs = load(folder / "differences.json")
    if diffs != difference_rows(folder.name, data, past, adjudication):
        raise ValueError("Stale differences")
    if not all(d["deepseek"] and d["gpt"] and d["reason"] and d["action"] for d in diffs):
        raise ValueError("Missing adjudication")


def _retained(text, *, paragraph=False, resolution=False):
    """Read an explicit disposition, preserving the earlier free-text evidence format."""
    text = text.strip()
    verb, sep, detail = text.replace(":", "：", 1).partition("：")
    if sep and verb.strip() in ("保留", "修改", "待核", "采纳", "待确认", "待裁决"):
        return verb.strip() == "保留" and bool(detail.strip())
    if resolution:
        # Legacy local resolutions were reasons without a disposition label.
        return bool(text) and text not in ("保留", "采纳") and not text.startswith(
            ("修改", "待核", "待确认", "待裁决")
        )
    return text == "保留" or (paragraph and text.startswith("保留"))


def review_blockers(folder, decisions):
    """Return open evidence keys. Several keys may document the same underlying issue."""
    comparison = get_raw(folder / "gpt-compare")
    resolutions = decisions.get("resolutions", {})

    def resolved(key, retained):
        if key in resolutions:
            return _retained(resolutions[key], resolution=True)
        return retained

    pending = set()
    evidence = {}
    for decision in comparison["decisions"]:
        key = f"{decision['source']}:{decision['index']}"
        if key in evidence or not decision["reason"].strip():
            raise ValueError("Incomplete or duplicate adjudication " + key)
        evidence[key] = decision
    for name, review in (
        ("双语", load(folder / "ds-check.json")["result"]),
        ("评分", get_raw(folder / "gpt-score")),
    ):
        for i, finding in enumerate(review["issues"], 1):
            key = f"{name}:{i}"
            decision = evidence.pop(key, None)
            if decision is None:
                # A local note cannot stand in for a missing independent adjudication.
                pending.add(key)
                continue
            # Local evidence can settle a disputed review. scoring.score separately
            # enforces every mandatory root on the effective, adjudicated findings.
            keep = (
                finding["severity"] in ("minor", "preference", "L", "P", "U")
                and not finding.get("required")
                and finding.get("item") != "B"
                and _retained(decision["action"])
            )
            if not resolved(key, keep):
                pending.add(key)
    if evidence:
        raise ValueError("Unmatched adjudication " + ", ".join(sorted(evidence)))
    for d in load(folder / "differences.json"):
        if not d["reason"].strip():
            raise ValueError("Incomplete adjudication " + d["id"])
        keep = d["kind"] in ("等义", "回译偏差") and _retained(d["action"], paragraph=True)
        if not resolved(d["id"], keep):
            pending.add(d["id"])
    return sorted(pending)


def finalize_score(root, version, previous=None):
    folder = root / "versions" / version
    rows = load(folder / "target.json")
    check_notes(root, version, rows)
    old = None
    if previous:
        prior_rows = load(root / "versions" / previous / "target.json")
        old = checked_score(root, previous, prior_rows, require_eligible=False)
    check_reviews(root, folder, rows, previous=previous)
    scoped = score_rows(root, rows)
    initial = get_raw(folder / "gpt-score")
    # A reviewer can propose a different severity. Require an explicit local decision per edit.
    edited = folder / "decisions.json"
    result = initial.copy()
    decisions = {}
    if edited.exists():
        decisions = load(edited)
        if decisions["target_sha256"] != scoring.make_scope(scoped)["target_sha256"]:
            raise ValueError("Decisions for another target")
        issues = list(result["issues"])
        for change in decisions.get("adjudications", []):
            if not change["reason"].strip():
                raise ValueError("Decision missing evidence")
            if "index" in change:
                index = change["index"] - 1
                if index < 0 or index >= len(issues) or issues[index] != change["original"]:
                    raise ValueError("Untraceable finding")
                issues[index] = change["replacement"]
            else:
                issues.append(change["addition"])
        result["issues"] = issues
        result["resolved"] = [
            x["root"] for x in decisions.get("closed", []) if x["evidence"].strip()
        ]
        if decisions.get("unchanged_evidence"):
            result["unchanged_verified"] = True
    score = scoring.score(scoped, result, old)
    if decisions.get("adjudications"):
        # Retain the independent assessment before cross-review, including any
        # missing or invalid citations that prevented an initial calculation.
        try:
            standalone = scoring.score(scoped, initial, old)
        except (ValueError, KeyError, TypeError) as exc:
            score["before_adjudication"] = {"incomplete": str(exc)}
        else:
            score["before_adjudication"] = {
                k: standalone[k] for k in ("A", "R", "T", "provisional")
            }
    if previous:
        score["review_changes"] = scoring.review_changes(old, score, prior_rows, rows)
    outstanding = review_blockers(folder, decisions)
    if outstanding:
        score["blockers"].append("需逐项核实或修订 " + "、".join(outstanding))
        score["eligible"] = False
    score["previous_version"] = previous
    score["evidence_sha256"] = score_evidence(folder, score)
    save(folder / "score.json", score)
    (folder / "score.md").write_text(scoring.markdown(score), encoding="utf-8")
    return score


def restore_tables(root, rows):
    by_id = {r["id"]: r for r in rows}
    assembled = []
    for r in load(root / "inputs/source.json"):
        if not r["zh"].strip() and r.get("table"):
            assembled.append({**r, "ja": "", "ruby": []})
        else:
            assembled.append(by_id[r["id"]])
    return assembled


def export(root, version, reviewed=False, destination=None, *, bilingual_page_breaks=()):
    from word_ja import export as export_word

    folder = root / "versions" / version
    rows = load(folder / "target.json")
    checked_target(root, rows)
    if reviewed:
        s = checked_score(root, version, rows)
        sessions = check_writing(root)
        check_reviews(root, folder, rows, readers=True, previous=s["previous_version"])
        for role in ("gpt-back", "gpt-score", "gpt-compare", "gpt-dharma"):
            get_raw(folder / role)
            session = load(folder / role / "receipt.json").get("identity")
            if not session or session in sessions:
                raise ValueError("独立译审会话缺失或复用 " + role)
            sessions.add(session)
        if (folder / "review-goals.json").exists():
            from revision_check import meets_requirements, verify

            goals = verify(root, version)
            if not meets_requirements(goals):
                raise ValueError("Task accuracy or blind reading goal unresolved. Export work draft.")
        decisions = load(folder / "reader-decisions.json")
        if decisions["target_sha256"] != s["target_sha256"]:
            raise ValueError("Reader decisions bound to other target")
        for key in ("sakana", "gpt-dharma"):
            findings = load(folder / (key + ".json"))["result"]["issues"]
            conclusions = decisions[key]
            if len(conclusions) != len(findings) or any(
                c.get("decision") != "retain" or not c.get("reason") or c.get("id") != f.get("id")
                for c, f in zip(conclusions, findings)
            ):
                raise ValueError("Unresolved or stale reader issue")
        if task_mode(root):
            from reader_outcomes import check_outcomes

            if s["A"] != 50 or s["provisional"]:
                raise ValueError("Accuracy not confirmed at 50/50. Export work draft.")
            if not check_outcomes(root, version)["passed"]:
                raise ValueError("Core comprehension or major reader issue unresolved. Export work draft.")
    complete = restore_tables(root, rows)
    save(folder / "aligned.json", complete)
    dest = destination or (root / "交付" if reviewed else folder / "工作稿")
    return export_word(complete, dest, "reviewed" if reviewed else "work",
                       bilingual_page_breaks=bilingual_page_breaks)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("version")
    p.add_argument("command", choices=("score", "work", "reviewed"))
    p.add_argument("--previous")
    p.add_argument("--out", type=Path)
    p.add_argument("--bilingual-page-break", action="append", default=[], metavar="ID",
                   help="仅在中日对照版指定段号前另起一页，可重复指定")
    a = p.parse_args()
    if a.command == "score":
        score = finalize_score(a.root, a.version, a.previous)
        print({k: score[k] for k in ("A", "R", "T", "eligible", "blockers")})
    else:
        export(a.root, a.version, a.command == "reviewed", a.out,
               bilingual_page_breaks=a.bilingual_page_break)
