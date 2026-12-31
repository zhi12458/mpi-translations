"""Read-only, source-bound comparison of successive MPI Japanese edition scores."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import scoring
import workflow
from official import load, sha


def check(ok, message):
    if not ok:
        raise ValueError(message)


def editions(root, names, applicability=None):
    """Support both the project workflow and standalone scoring.py outputs."""
    check(len(names) >= 2 and len(names) == len(set(names)), "至少需要两个不同版本")
    previous = prior_name = None
    for name in names:
        folder = Path(root) / "versions" / name
        report = load(folder / "score.json")
        aligned = folder / "aligned.json"
        if "evidence_sha256" in report or (folder / "target.json").exists():
            target = load(folder / "target.json")
            workflow.checked_score(Path(root), name, target, require_eligible=False)
            if aligned.exists():
                visible = [r for r in load(aligned) if r["zh"].strip() or r["ja"].strip()]
                check(visible == target, f"{name} 导出与送审正文不符")
            rows = workflow.score_rows(Path(root), target)
        else:
            rows = load(aligned)
        check(report["manual_sha256"] == rows[0].get("manual_sha256", scoring.MANUAL_SHA256), f"{name} 手册有变")
        if previous:
            check(report["scope_sha256"] == previous["scope_sha256"], "版本审议范围不同")
            if report["previous_sha256"] is not None:
                check(report["previous_sha256"] == previous["target_sha256"], "版本顺序不符")
            if report.get("previous_version"):
                check(report["previous_version"] == prior_name, "版本链不连续")
        # Recalculate only the arithmetic. The original release blockers and adjudications stand.
        replay = scoring.score(rows, dict(report, resolved=[]), applicability=applicability)
        for key in (
            "rule_version",
            "source_sha256",
            "issues",
            "items",
            "A",
            "R",
            "T",
            "provisional",
        ):
            check(report[key] == replay[key], f"{name} 历史记录无法复算 {key}")
        check(report["T"] is not None and report["materials_complete"], f"{name} 缺完整审议资料")
        yield name, (rows, report, sha((folder / "score.json").read_bytes()))
        previous, prior_name = report, name


def summary(report):
    # A unit hit twice in one criterion counts at its highest severity, matching scoring.py.
    counts = {
        group: {
            level: sum(it[level] for k, it in report["items"].items() if k.startswith(group))
            for level in "LMS"
        }
        for group in "AR"
    }
    return {k: report[k] for k in ("A", "R", "T", "items", "provisional")} | {"counts": counts}


def build_template(meta, refs, prior=None):
    cases = []
    baseline = next(iter(meta["targets"]))
    carried = set()
    for key, old in (prior or {}).items():
        versions = {name: ["?", ""] for name in meta["targets"]}
        versions[baseline] = list(old["versions"][baseline])
        bound = [ref for ref in old["refs"] if ref in refs]
        carried.update(bound)
        cases.append(dict(key=f"K{len(cases)+1:02}", unit=old["unit"], item=old["item"],
                          prior_key=key, prior_reason=old["reason"], refs=bound,
                          reason="", versions=versions))
    for ref, issue in refs.items():
        if ref in carried:
            continue
        versions = {name: ["?", ""] for name in meta["targets"]}
        versions[ref.rsplit(":", 1)[0]] = [issue["severity"], issue["ja_quote"]]
        cases.append(
            {
                "key": f"K{len(cases)+1:02}",
                "unit": issue["unit"],
                "item": issue["item"],
                "refs": [ref],
                "reason": "",
                "versions": versions,
            }
        )
    return {**meta, "cases": cases}


def validate_review(case, last):
    """The review is for this comparison's final target, not the prior adjudication."""
    key = case["key"]
    review = case.get("review")
    check(isinstance(review, dict), f"{key} 缺少本轮独立复核")
    for field in ("source", "impact", "counterevidence", "reason"):
        check(isinstance(review.get(field), str) and review[field].strip(),
              f"{key} 缺少复核证据 {field}")
    level = case["versions"][last][0]
    check(review.get("decision") == level, f"{key} 裁决与末版等级不符")
    if level == "U":
        check(type(review.get("critical")) is bool, f"{key} 须说明待确认项是否关键")
    else:
        check("critical" not in review, f"{key} 仅待确认项填写 critical")


def resolve_cases(ledger, meta, refs, data, scope, prior=None):
    """Require a judgment for every edition, also for a finding first noticed later."""
    check(ledger.get("targets") == meta["targets"], "台账译稿版本不符")
    for field in ("scope_sha256", "reports"):
        check(ledger.get(field) == meta[field], f"台账依据已变化 {field}")
    check(ledger.get("prior_history_sha256") == meta.get("prior_history_sha256"),
          "台账与上轮同口径复核记录不符")
    baseline = next(iter(data))
    last = next(reversed(data))
    reviewed = "adjudicator" in ledger
    if reviewed:
        check(isinstance(ledger["adjudicator"], str) and ledger["adjudicator"].strip(),
              "缺少独立复核会话编号")
    pending = dict(prior or {})
    seen, keys = set(), set()
    cases = []
    findings = {name: [] for name in data}
    texts = {name: {r["id"]: r for r in rows} for name, (rows, _, _) in data.items()}
    for case in ledger["cases"]:
        key, item, unit = case["key"], case["item"], case["unit"]
        check(key.strip() and key not in keys, f"根因记录号重复或为空 {key}")
        keys.add(key)
        check(case["reason"].strip(), f"{key} 缺少原文依据与跨版判定理由")
        check(item in scoring.RUBRIC and unit in scope["applicable"][item], f"{key} 适用单元不符")
        check(set(case["versions"]) == data.keys(), f"{key} 须逐版核实")
        if reviewed:
            validate_review(case, last)
        else:
            check("review" not in case, f"{key} 缺少独立复核会话编号")
        check(isinstance(case["refs"], list), f"{key} refs 须为数组")
        if "prior_key" in case:
            old = pending.pop(case["prior_key"], None)
            check(old is not None, f"{key} 未知或重复的上轮根因")
            check((unit, item, case.get("prior_reason")) ==
                  (old["unit"], old["item"], old["reason"]), f"{key} 上轮根因发生变化")
            check(set(old["refs"]) & refs.keys() <= set(case["refs"]), f"{key} 基线引用缺失")
            level, quote = old["versions"][baseline]
            check(not quote or quote == case["versions"][baseline][1], f"{key} 基线引句已换")
            check(case["versions"][baseline][0] == level or case["reason"] != old["reason"],
                  f"{key} 修改基线判定须给出新的复核理由")
        reported = set()
        for ref in case["refs"]:
            check(ref in refs and ref not in seen, f"{key} 未知或重复引用 {ref}")
            check(refs[ref]["unit"] == unit, f"{key} 引用与原文单元不符 {ref}")
            seen.add(ref)
            reported.add(ref.rsplit(":", 1)[0])
        if item == "R5":
            left, a, right, b = scope["joins"][unit]
            positions, zh = [left, right], f"{a} → {b}"
        elif item == "R6":
            positions, zh = [unit], next(iter(texts.values()))[unit]["zh"]
        else:
            positions, zh = [unit.rsplit(".", 1)[0]], scope["units"][unit]
        status = {}
        active = discovered = False
        for i, name in enumerate(data):
            level, quote = case["versions"][name]
            check(level in ("L", "M", "S", "-") or (reviewed and level in ("P", "U")),
                  f"{key} {name} 缺少明确判定或独立复核")
            omission = item == "A4" and level != "-" and quote == ""
            check(
                omission
                or (quote.strip() and any(quote in texts[name][p]["ja"] for p in positions)),
                f"{key} {name} 缺少对应日文原句",
            )
            if level == "-":
                excluded = name in reported or (not i and "prior_key" in case)
                state = "已修复" if active else ("复核排除" if excluded else "无此问题")
            else:
                critical = level == "U" and name == last and case["review"]["critical"]
                if level == "P":
                    state = "表达偏好"
                elif level == "U":
                    state = "关键待确认" if critical else "待确认"
                elif not i:
                    state = "基线" if name in reported else "基线追认"
                elif not active:
                    state = "新增"
                elif name in reported and not discovered:
                    state = "新发现"
                else:
                    state = "遗留"
                findings[name].append(
                    {
                        "root": key,
                        "item": item,
                        "unit": unit,
                        "severity": level,
                        "ja_quote": quote,
                        "level": 3 if level in ("P", "U") else 2,
                        "required": level in ("M", "S") or critical,
                        "reason": case["reason"],
                        "suggestion": "见跨版判定依据",
                    }
                )
            status[name] = state
            active = level in ("L", "M", "S")
            discovered = active and (discovered or name in reported or (not i and "prior_key" in case))
        cases.append({**case, "zh": zh, "status": status})
    check(not pending, "上轮计分根因未逐项核实 " + "、".join(pending))
    check(seen == refs.keys(), "历史计分意见未逐项核实 " + "、".join(sorted(refs.keys() - seen)))
    return cases, findings


def paired_score(name, edition, refs, findings, applicability, *, reviewed=False):
    rows, report, _ = edition
    # Keep unscored preferences, pending questions and proofing notes separate.
    other = [
        dict(f, root=f"note-{i}")
        for i, f in enumerate(report["issues"], 1)
        if f"{name}:{i}" not in refs
    ]
    review = dict(report, resolved=[], issues=other + findings)
    result = summary(scoring.score(rows, review, applicability=applicability))
    if reviewed:
        result["critical_pending"] = [f["root"] for f in review["issues"]
                                      if f["severity"] == "U" and f["required"]]
    return result


def carry_prior(history, meta, data, refs, scope, applicability):
    """Verify and project the previous paired result onto the new baseline."""
    name = next(iter(data))
    check(history.get("manual_sha256") == data[name][1]["manual_sha256"]
          and history.get("rule_version") == scoring.RULES
          and history.get("scope_sha256") == meta["scope_sha256"]
          and history.get("targets", {}).get(name) == meta["targets"][name]
          and history.get("reports", {}).get(name) == meta["reports"][name]
          and history.get("paired", {}).get(name) and isinstance(history.get("cases"), list),
          "上轮记录缺少基线复算，或评分规则、原文、译稿、评分记录有变")
    base_refs = {k: v for k, v in refs.items() if k.rsplit(":", 1)[0] == name}
    base = dict(scope_sha256=meta["scope_sha256"], targets={name: meta["targets"][name]},
                reports={name: meta["reports"][name]})
    reviewed = "adjudicator" in history
    if reviewed:
        check(name == next(reversed(history["targets"])), "独立复核记录须以末版接续")
        base["adjudicator"] = history["adjudicator"]
    cases = [
        {**{k: c[k] for k in ("key", "item", "unit", "reason")},
         **({"review": c.get("review")} if reviewed else {}),
         "refs": [k for k in c["refs"] if k in base_refs],
         "versions": {name: c["versions"][name]}}
        for c in history["cases"]
    ]
    _, findings = resolve_cases(dict(base, cases=cases), base, base_refs, {name: data[name]}, scope)
    replay = paired_score(name, data[name], base_refs, findings[name], applicability, reviewed=reviewed)
    check(history["paired"][name] == replay, "上轮基线问题与复算分不一致")
    return {c["key"]: c for c in cases if c["versions"][name][0] != "-"}


def compare(root, versions, ledger=None, *, template=False, applicability=None, prior_history=None):
    data = dict(editions(root, versions, applicability))
    scope = scoring.make_scope(data[versions[0]][0], applicability=applicability)
    meta = {
        "scope_sha256": scope["scope_sha256"],
        "targets": {name: d[1]["target_sha256"] for name, d in data.items()},
        "reports": {name: d[2] for name, d in data.items()},
    }
    refs = {
        f"{name}:{i}": f
        for name, (_, report, _) in data.items()
        for i, f in enumerate(report["issues"], 1)
        if f["item"] != "B" and f["severity"] in ("L", "M", "S")
    }
    prior = None
    if prior_history is not None:
        prior = carry_prior(prior_history, meta, data, refs, scope, applicability)
        meta["prior_history_sha256"] = sha(json.dumps(prior_history, ensure_ascii=False,
                                                    sort_keys=True, separators=(",", ":")).encode())
    if template:
        return build_template(meta, refs, prior)
    result = {
        **meta,
        "rule_version": scoring.RULES,
        "manual_sha256": data[versions[0]][1]["manual_sha256"],
        "historical": {name: summary(d[1]) for name, d in data.items()},
        "references": refs,
    }
    if ledger is not None:
        reviewed = "adjudicator" in ledger
        check(reviewed or "adjudicator" not in (prior_history or {}),
              "接续已独立复核的台账须填写本轮复核记录")
        if reviewed:
            result["adjudicator"] = ledger["adjudicator"]
            if prior_history is not None:
                check(ledger["adjudicator"] != prior_history.get("adjudicator"),
                      "本轮独立复核须另开会话")
                baseline = versions[0]
                result["frozen_baseline"] = {baseline: deepcopy(prior_history["paired"][baseline])}
        cases, findings = resolve_cases(ledger, meta, refs, data, scope, prior)
        result.update(cases=cases, paired={})
        for name, edition in data.items():
            result["paired"][name] = paired_score(name, edition, refs, findings[name], applicability,
                                                  reviewed=reviewed)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("versions", nargs="+")
    parser.add_argument("--applicability", type=Path)
    parser.add_argument("--prior-history", type=Path, help="含本轮基线的上轮同口径复算记录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--template", action="store_true")
    mode.add_argument("--ledger", type=Path)
    args = parser.parse_args()
    result = compare(
        args.root,
        args.versions,
        load(args.ledger) if args.ledger else None,
        template=args.template,
        applicability=load(args.applicability) if args.applicability else None,
        prior_history=load(args.prior_history) if args.prior_history else None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
