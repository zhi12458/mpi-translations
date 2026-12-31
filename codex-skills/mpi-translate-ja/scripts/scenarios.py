"""Supplementary excerpt tests. Never alter the formal reading record or rubric."""

import json

from official import encode, sha
from reader_outcomes import READERS, required

STATUSES = ("resolved", "partial", "misread", "unknown")


def _keys(obj, names, context):
    if not isinstance(obj, dict) or not obj or set(obj) != set(names):
        raise ValueError(f"{context} 须逐项覆盖且不可混入其他记录")


def _items(plan):
    items = {}
    for name, session in plan["sessions"].items():
        paragraphs = session["paragraphs"]
        if not session["items"] or not paragraphs or len(set(paragraphs)) != len(paragraphs):
            raise ValueError(f"{name} 节选或题单为空，或段号重复")
        for row in session["items"]:
            key = required(row, "id")
            required(row, "question")
            if key in items or "/" in key or not row["criteria"] or not row["anchors"]:
                raise ValueError(f"{key} 题号重复、含斜线或缺少判据或定位")
            for unit in row["anchors"]:
                if unit.split(".", 1)[0] not in paragraphs:
                    raise ValueError(f"{key} 缺少节选 {unit}")
            for dimension in row["criteria"]:
                required(row["criteria"], dimension)
            items[key] = (name, row)
    if not items:
        raise ValueError("缺少补测题")
    return items


def prompts(plan, session):
    """Question text in registered order. Relabel keys locally before sending."""
    if session not in plan["sessions"]:
        raise ValueError("未登记场次")
    return {k: row["question"] for k, (name, row) in _items(plan).items() if name == session}


def _counts(items):
    failed = [key for key, row in items.items() if not row["passed"]]
    return dict(total=len(items), passed=len(items) - len(failed), failed=failed, overall=not failed)


def evaluate(plan, answers, judgments, *, target_sha256=None):
    """Verify one edition. Preserve separate questions even when their anchors coincide."""
    registry = _items(plan)
    _keys(answers, registry, "补测回答")
    _keys(judgments, registry, "补测裁决")
    items = {}
    for key, (session, row) in registry.items():
        _keys(answers[key], READERS, key)
        _keys(judgments[key], row["criteria"], key)
        dimensions = {}
        for dimension in row["criteria"]:
            judges = judgments[key][dimension]
            _keys(judges, READERS, f"{key}/{dimension}")
            for reader, verdict in judges.items():
                required(verdict, "reason")
                if (verdict["status"] not in STATUSES or
                        required(verdict, "quote") not in required(answers[key], reader)):
                    raise ValueError(f"{key}/{dimension}/{reader} 状态不符或引文不在原答中")
            dimensions[dimension] = dict(judges, passed=all(x["status"] == "resolved"
                                                            for x in judges.values()))
        items[key] = dict(session=session, dimensions=dimensions,
                          passed=all(d["passed"] for d in dimensions.values()))
    sessions = {s: _counts({k: v for k, v in items.items() if v["session"] == s})
                for s in plan["sessions"]}
    return dict(plan_sha256=sha(encode(plan)), target_sha256=target_sha256,
                answers_sha256=sha(encode(answers)), judgments_sha256=sha(encode(judgments)),
                items=items, sessions=sessions, **_counts(items))


def _match(old, new, baseline):
    """Retain the old key when carried. Otherwise match the baseline wording as well."""
    if (old["unit"], old["item"]) != (new["unit"], new["item"]):
        return False
    if "prior_key" in new:
        return new["prior_key"] == old["key"]
    a = old["versions"][baseline][1]
    b = new["versions"][baseline][1]
    return bool(a and b and (a in b or b in a))


def template(plan, previous, current):
    """Prepare a local crosswalk. Never infer a disposition from an absent comment."""
    old = {row["key"]: row for row in previous["cases"]}
    decisions = {}
    for risk in plan["risks"]:
        key = required(risk, "id")
        if key in decisions or not risk["links"] or not risk["tests"]:
            raise ValueError(f"{key} 问题重复或缺少裁决及补测关联")
        links = {}
        for ref in risk["links"]:
            candidates = [c["key"] for c in current["cases"] if _match(old[ref], c, plan["baseline"])]
            links[ref] = candidates[0] if len(candidates) == 1 else ""
        decisions[key] = dict(links=links, disposition="", rationale="")
    return decisions


def track(plan, result, previous, current, decisions, prior_rows):
    """Cross-check archived roots and older reader comments against verified histories."""
    base = plan["baseline"]
    digest = sha(json.dumps(previous, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())
    if (current.get("prior_history_sha256") != digest or not current.get("adjudicator")
            or next(iter(current["targets"])) != base or next(reversed(previous["targets"])) != base
            or previous["targets"][base] != current["targets"][base]
            or result["plan_sha256"] != sha(encode(plan))):
        raise ValueError("补测登记、基线译稿或独立裁决链不符")
    _keys(decisions, template(plan, previous, current), "历史问题")
    origins = {f'{r["version"]}/{r["reader"]}/{r["id"]}#{r["index"]}': r for r in prior_rows}
    pending = {k for k, r in origins.items() if r["disposition"] != "resolved"}
    if pending - {r.get("origin") for r in plan["risks"]}:
        raise ValueError("前轮未解决的重要意见须继续追踪")
    old = {c["key"]: c for c in previous["cases"]}
    new = {c["key"]: c for c in current["cases"]}
    registry = _items(plan)
    rows, assigned = [], {}
    for risk in plan["risks"]:
        key, origin = risk["id"], risk.get("origin")
        if origin and (origin not in origins or not set(origins[origin]["cases"]) <= set(risk["links"])):
            raise ValueError(f"{key} 历史意见与裁决号不符")
        entry = decisions[key]
        _keys(entry["links"], risk["links"], key)
        state = entry["disposition"]
        if state not in ("resolved", "pending", "open"):
            raise ValueError(f"{key} 缺少处理状态")
        links, tests = [], {}
        anchors = set()
        for test in risk["tests"]:
            q, sep, dim = test.partition("/")
            item = result["items"][q]
            tests[test] = (item["dimensions"][dim] if sep else item)["passed"]
            anchors.update(registry[q][1]["anchors"])
        for ref, link in entry["links"].items():
            case = new.get(link)
            if not case or case["unit"] not in anchors or not _match(old[ref], case, base):
                raise ValueError(f"{key} {ref} 单元、评项或原引文不符")
            if assigned.setdefault(link, ref) != ref:
                raise ValueError(f"{key} {link} 不可合并不同旧问题")
            links.append(dict(previous=ref, key=link, unit=case["unit"], item=case["item"],
                              quote=case["versions"][base][1], decision=case["review"]["decision"],
                              reason=case["review"]["reason"]))
        if state == "resolved" and (not all(tests.values())
                                    or any(x["decision"] not in ("-", "P") for x in links)):
            raise ValueError(f"{key} 补测未过、仍有偏差或待核，不能关闭")
        rows.append(dict(id=key, topic=risk["topic"], origin=origin, links=links, tests=tests,
                         disposition=state, rationale=required(entry, "rationale")))
    return dict(plan_sha256=sha(encode(plan)), result_sha256=sha(encode(result)),
                history_sha256=sha(encode(current)), prior_history_sha256=digest,
                prior_rows_sha256=sha(encode(prior_rows)), rows=rows,
                open=[r["id"] for r in rows if r["disposition"] == "open"],
                pending=[r["id"] for r in rows if r["disposition"] == "pending"],
                overall=all(r["disposition"] == "resolved" for r in rows))
