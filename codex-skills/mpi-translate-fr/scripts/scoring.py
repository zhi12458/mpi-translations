"""Recompute French V2 scores from located findings, independently of model totals."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

RULES = "MPI-fr-202612-V2"
MANUAL_SHA256 = "31e34c748cea5c7f8f621b21817d32adc99e5a07a65aff2d2df24f2486411cab"
ORIGINAL_MANUAL_SHA256 = "003d5c396052356f954e27a1c18af0ddef3d0b20c17afa657c26685d2a7f042b"
RUBRIC = {
    "A1": ("忠实原意", 10), "A2": ("概念准确", 10), "A3": ("术语准确", 5),
    "A4": ("内容完整", 10), "A5": ("逻辑准确", 8), "A6": ("语气恰当", 7),
    "R1": ("言简意赅", 10), "R2": ("清晰易懂", 10), "R3": ("自然流畅", 10),
    "R4": ("符合法语表达习惯", 8), "R5": ("逻辑连贯", 7), "R6": ("文体适切", 5),
}
READING = ("内容易懂性", "语言自然流畅性", "逻辑及篇章连贯性", "文体及文化适切性", "整体阅读体验")


def _require(test, message):
    if not test:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _ids(values, label):
    _require(isinstance(values, list) and all(map(_text, values)), f"{label} 须为编号列表")
    _require(len(set(values)) == len(values), f"{label} 编号重复")
    return set(values)


def _check_parts(text, parts):
    _require(isinstance(parts, list) and parts and all(map(_text, parts)), "原文切分为空")
    _require("".join("".join(parts).split()) == "".join(text.split()), "切分须逐字保留原文和语序")


def validate_focus(unit, focus):
    """Keep the source-side reading separate from any proposed translation."""
    _require(isinstance(focus, dict) and set(focus) == {"kind", "voice", "source", "reading"}
             and focus["kind"] in ("经文", "论典", "注文", "转述", "法义")
             and all(map(_text, focus.values())), f"{unit} 缺少引文或法义的类别、归属、出处或校读依据")


def make_scope(rows, *, applicability=None, prior_scope=None):
    """Separate semantic fragments, actual sentence joins and paragraphs before review."""
    _require(isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows), "缺少中法段落")
    paragraphs = [r.get("id") for r in rows]
    _ids(paragraphs, "原段")
    units, joins, focus = {}, {}, {}
    last = None
    for row in rows:
        key, zh = row["id"], row.get("zh")
        _require(_text(zh) and isinstance(row.get("fr"), str), f"{key} 缺少原文或法语栏")
        sentences = row.get("sentences")
        if sentences is None:
            sentences = [x.strip() for x in re.findall(r'.+?(?:[。！？!?]+[”’」』）】》"]*|\n+|\Z)', zh, re.S)
                         if x.strip()]
        _check_parts(zh, sentences)
        fragments = row.get("units", sentences)
        _check_parts(zh, fragments)
        for i, text in enumerate(fragments, 1):
            units[f"{key}.{i}"] = text
        marks = row.get("focus", {})
        _require(isinstance(marks, dict), f"{key} 专项范围须为对象")
        for unit, entry in marks.items():
            _require(unit in units and unit.rpartition(".")[0] == key, f"{unit} 专项编号与原段不符")
            validate_focus(unit, entry)
            focus[unit] = entry
        for sentence in sentences:
            if last:
                joins[f"J{len(joins) + 1}"] = [*last, key, sentence]
            last = (key, sentence)
    _ids([*paragraphs, *units, *joins], "原段、单元及衔接点")
    ranges = {k: list(joins if k == "R5" else paragraphs if k == "R6" else units) for k in RUBRIC}
    reasons = {} if joins else {"R5": "仅一句，无句间或段间衔接点"}
    _require(applicability is None or isinstance(applicability, dict), "适用范围须按项目提供")
    for item, spec in (applicability or {}).items():
        _require(item in RUBRIC and isinstance(spec, dict) and _text(spec.get("reason")),
                 f"{item} 调整适用范围须说明原因")
        selected = _ids(spec.get("ids"), item)
        _require(selected <= set(ranges[item]), f"{item} 适用单元越界")
        ranges[item] = [u for u in ranges[item] if u in selected]
        reasons[item] = spec["reason"]
    scope = {
        "rule_version": RULES, "manual_sha256": MANUAL_SHA256,
        "source_sha256": _digest([[r["id"], r["zh"]] for r in rows]),
        "paragraphs": paragraphs,
        "units": units, "joins": joins, "applicable": ranges, "reasons": reasons,
    }
    if focus:
        scope["focus"] = focus
    # Replay pre-publication evidence only if the entire old scope still matches.
    if prior_scope and prior_scope != _digest(scope):
        original = {**scope, "manual_sha256": ORIGINAL_MANUAL_SHA256}
        if prior_scope == _digest(original):
            scope = original
    return {**scope, "scope_sha256": _digest(scope),
            "target_sha256": _digest([[r["id"], r["fr"]] for r in rows])}


def band(n, light, medium, severe):
    """V2 p.24 uses strict >10% and >30% boundaries. First match wins."""
    _require(all(type(v) is int and v >= 0 for v in (n, light, medium, severe))
             and light + medium + severe <= n, "偏差计数或适用单元数无效")
    if n == 0:
        return None
    if severe == n:
        return 0
    if severe >= 2 or (medium >= 3 and 10 * medium > 3 * n):
        return 20
    if severe or (medium >= 2 and 10 * medium > n) or (light >= 3 and 10 * light > 3 * n):
        return 40
    if medium or (light >= 2 and 10 * light > n):
        return 60
    return 80 if light else 100


def _findings(data, scope, covered):
    rows = {r["id"]: r for r in data["rows"]}
    allowed = {k: set(v) for k, v in scope["applicable"].items()}
    roots, result = {}, []
    _require(isinstance(data.get("issues"), list), "缺少审议意见列表")
    for issue in data["issues"]:
        _require(isinstance(issue, dict), "审议意见应为对象")
        root, k, unit, s = (issue.get(key) for key in ("root", "item", "unit", "severity"))
        _require(_text(root) and _text(k) and (k in RUBRIC or k == "T"), "无效问题号或项目")
        _require(roots.setdefault(root, k) == k, f"{root} 同一根因不得跨项扣分")
        _require(_text(unit) and unit in allowed.get(k, scope["units"]), f"{root} 单元不适用于 {k}")
        _require(s in ("L", "M", "S", "P", "U") and (k != "T" or s == "L"), f"{root} 偏差程度无效")
        _require(type(issue.get("level")) is int and issue["level"] in (1, 2, 3), f"{root} 处理级别无效")
        _require(_text(issue.get("reason")) and _text(issue.get("suggestion")), f"{root} 缺少依据或处理建议")
        _require(type(issue.get("required")) is bool, f"{root} 未说明是否必改或必须确认")
        _require(s != "P" or not issue["required"], f"{root} 偏好不作必改")
        if k == "R5":
            p, a, q, b = scope["joins"][unit]
            ids, zh = list(dict.fromkeys((p, q))), f"{a} → {b}"
        elif k == "R6":
            ids, zh = [unit], rows[unit]["zh"]
        else:
            ids, zh = [unit.rsplit(".", 1)[0]], scope["units"][unit]
        _require(set(ids) <= covered, f"{root} 意见涉及未覆盖原段")
        quote = issue.get("fr_quote")
        _require((_text(quote) and any(quote in rows[p]["fr"] for p in ids))
                 or (quote == "" and (k == "A4" or s == "U")), f"{root} 未在对应法文中找到引文")
        required = issue["required"] or k == "T" or s in ("S", "M")
        result.append({**issue, "required": required, "paragraphs": ids, "zh": zh,
                       "status": "待确认" if s == "U" else "待处理" if required else "已记录"})
    return result


def _item(k, scope, issues, complete):
    name, weight = RUBRIC[k]
    n = len(scope["applicable"][k])
    worst, notes = {}, {"P": set(), "U": set()}
    for f in issues:
        if f["item"] != k:
            continue
        u, s = f["unit"], f["severity"]
        if s in notes:
            notes[s].add(u)
        else:
            worst[u] = max(s, worst.get(u, "L"), key="LMS".index)
    counts = Counter(worst.values())
    percent = band(n, counts["L"], counts["M"], counts["S"])
    return {
        "name": name, "max": weight, "N": n,
        **{s: counts[s] for s in "LMS"}, **{s: len(v) for s, v in notes.items()},
        "band": "N/A" if not n else percent if complete else None,
        "score": weight if not n else weight * percent / 100 if complete else None,
        "reason": scope["reasons"].get(k, ""),
        "provisional": bool(notes["U"]) or (not complete and n > 0),
    }


def _corrections(raw, items, totals):
    _require(isinstance(raw, dict), "原始评分须为对象")
    maximum = {k: spec[1] for k, spec in RUBRIC.items()} | {"A": 50, "R": 50, "T": 100}
    result = []
    for key, original in raw.items():
        _require(key in maximum and type(original) in (int, float) and 0 <= original <= maximum[key],
                 f"{key} 原始评分无效")
        computed = items[key]["score"] if key in items else totals[key]
        if computed == original:
            continue
        if computed is None:
            reason = "未能完整审议或无法判断准确性，暂不计分"
        elif key in items:
            it = items[key]
            label = "N/A" if it["band"] == "N/A" else f"{it['band']}%"
            reason = f"按 {label} 档复算，偏好 P 和待确认 U 不扣分"
        else:
            reason = "按 V2 十二项复算汇总"
        result.append({"item": key, "raw": original, "recomputed": computed, "reason": reason})
    return result


def check_passages(rows, response):
    """Check evidence coverage and anchors. Meaning is assessed by the bilingual reviewer."""
    focus = {key for row in rows for key in row.get("focus", {})}
    if not focus and not (isinstance(response, dict) and response.get("checks")):
        return []
    _require(isinstance(response, dict), "缺少引文及法义专项核对")
    checks = response.get("checks", [])
    _require(isinstance(checks, list) and all(isinstance(c, dict) for c in checks),
             "专项核对须为列表")
    checked = _ids([c.get("unit") for c in checks], "专项核对")
    _require(checked == focus, "引文及法义专项核对缺失或越界 " + "、".join(sorted(checked ^ focus)))
    texts = {r["id"]: r["fr"] for r in rows}
    required = {}
    issues = response.get("issues", [])
    _require(isinstance(issues, list) and all(isinstance(i, dict) for i in issues), "审议意见须为列表")
    for issue in issues:
        item = issue.get("item")
        if (item in RUBRIC and item.startswith("A")
                and (issue.get("required") is True or issue.get("severity") in ("S", "M"))):
            required.setdefault(issue.get("unit"), []).append(issue)
    for c in checks:
        unit, quote, result = c["unit"], c.get("fr_quote"), c.get("verdict")
        _require(all(_text(c.get(k)) for k in ("zh_to_fr", "fr_to_zh")), f"{unit} 缺少双向核对依据")
        _require(result in ("相符", "增义", "漏义", "误译", "待核"), f"{unit} 专项结论无效")
        _require((_text(quote) and quote in texts[unit.rpartition(".")[0]])
                 or (quote == "" and result == "漏义"), f"{unit} 未在本段找到法文证据")
        if result == "相符":
            _require(not c.get("root") and unit not in required, f"{unit} 相符项与准确性必改项矛盾")
            continue
        root = c.get("root")
        _require(_text(root) and any(
            i.get("root") == root and (quote or i["item"] == "A4")
            and i.get("severity") in (("U",) if result == "待核" else ("S", "M", "L"))
            for i in required.get(unit, [])
        ), f"{unit} 专项偏差或重大疑义须关联同单元的准确性必改项")
    return checks


def score(data: dict) -> dict:
    """Return a review report. Only a checked follow-up can authorize French-only reading."""
    _require(isinstance(data, dict), "评分输入须为对象")
    sc = make_scope(data.get("rows"), applicability=data.get("applicability"),
                    prior_scope=data.get("scope_sha256"))
    for key in ("scope_sha256", "target_sha256"):
        _require(data.get(key) == sc[key], f"审议版本不一致 {key}")
    for key in ("accuracy_assessable", "materials_complete"):
        _require(type(data.get(key)) is bool, f"{key} 须为布尔值")
    covered = _ids(data.get("coverage"), "coverage")
    _require(covered <= set(sc["paragraphs"]), "覆盖范围含未知原段")
    missing = [p for p in sc["paragraphs"] if p not in covered]
    blanks = [r["id"] for r in data["rows"] if not r["fr"].strip()]
    strengths = data.get("strengths", [])
    _require(isinstance(strengths, list) and all(map(_text, strengths)), "优点须逐条列出")
    issues = _findings(data, sc, covered)
    checks = check_passages(data["rows"], data)
    previous = data.get("previous")
    prior, summary = set(), None
    if previous is not None:
        _require(isinstance(previous, dict) and previous.get("scope_sha256") == sc["scope_sha256"]
                 and previous.get("rule_version") == RULES, "前后原文、范围或规则版本不同")
        prior_digest = _digest({k: v for k, v in previous.items() if k != "report_sha256"})
        _require(previous.get("report_sha256") == prior_digest, "上轮审议报告摘要不符")
        prior = _ids(previous.get("required_roots"), "上轮必改项")
        summary = {k: previous[k] for k in ("report_sha256", "target_sha256", "A", "R", "T", "provisional")}
    resolved = data.get("resolved", [])
    _require(isinstance(resolved, list) and all(isinstance(x, dict) and _text(x.get("evidence"))
             for x in resolved), "核销须说明复核依据")
    closed = _ids([x.get("root") for x in resolved], "核销")
    active = {f["root"] for f in issues if f["required"]}
    _require(closed <= prior and not closed & active, "核销编号与前后两版待处理项冲突")
    pending = sorted((prior - closed) | active)
    complete = not missing and not blanks and data["accuracy_assessable"]
    items = {k: _item(k, sc, issues, complete) for k in RUBRIC}
    provisional = not data["materials_complete"] or not complete or any(f["severity"] == "U" for f in issues)
    blockers = []
    if previous is None:
        blockers.append("初评须经独立复核")
    if missing:
        blockers.append("未覆盖原段 " + "、".join(missing))
    if blanks:
        blockers.append("法语缺段 " + "、".join(blanks))
    if not data["materials_complete"]:
        blockers.append("资料不全")
    if not data["accuracy_assessable"]:
        blockers.append("准确性无法判断")
    if pending:
        blockers.append("必改或关键待确认项尚未解决并复核 " + "、".join(pending))
    a = r = t = grade = None
    if complete:
        a, r = [round(sum(v["score"] for k, v in items.items() if k[0] == part), 1) for part in "AR"]
        t = round(a + r, 1)
        if t < 80:
            blockers.append("总分低于 80")
        if a < 40:
            blockers.append("准确性低于 40")
        if not provisional:
            grade = next(name for threshold, name in [(90, "优秀"), (80, "良好"), (70, "基本合格"),
                                                      (50, "不合格"), (0, "严重不合格")] if t >= threshold)
    totals = {"A": a, "R": r, "T": t}
    raw = data.get("raw_scores", {})
    report = {
        **{k: sc[k] for k in ("rule_version", "manual_sha256", "scope_sha256", "source_sha256", "target_sha256")},
        **totals, "grade": grade, "provisional": provisional, "items": items,
        "coverage": data["coverage"], "missing": missing, "blanks": blanks, "strengths": strengths,
        "accuracy_assessable": data["accuracy_assessable"], "materials_complete": data["materials_complete"],
        "issues": issues, "raw_scores": raw, "corrections": _corrections(raw, items, totals),
        "previous": summary, "resolved": resolved, "required_roots": pending,
        "R35_observation": None if r is None else r >= 35, "eligible": not blockers, "blockers": blockers,
    }
    if checks:
        report["checks"] = checks
    return {**report, "report_sha256": _digest(report)}


def reading_score(ratings):
    """One isolated reader's five-point observations. Never added to bilingual scores."""
    _require(isinstance(ratings, dict) and set(ratings) == set(READING), "须分别填写五项阅读观察")
    for key, value in ratings.items():
        _require(isinstance(value, dict) and type(value.get("score")) is int and 1 <= value["score"] <= 5
                 and _text(value.get("location")) and _text(value.get("evidence")), f"{key} 须有位置、依据和 1 至 5 分评分")
    return {"trial_only": True, "out_of": 25, "points": sum(v["score"] for v in ratings.values()),
            "ratings": ratings}


def main():
    parser = argparse.ArgumentParser(description="复算法语 V2 评分，输出 JSON 至标准输出")
    parser.add_argument("mode", choices=("scope", "score", "reading"))
    parser.add_argument("input", help="JSON 文件路径，使用 - 读取标准输入")
    args = parser.parse_args()
    try:
        data = json.loads(sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8"))
        if args.mode == "scope":
            report = make_scope(data["rows"], applicability=data.get("applicability"))
        elif args.mode == "score":
            report = score(data)
        else:
            report = reading_score(data)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
