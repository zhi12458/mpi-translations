"""Offline diagnostics for locked translations. No grading or publication approval."""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations
import re
import unicodedata

from source_fr import digest, present


def _rows(data):
    if not isinstance(data, list) or not data:
        raise ValueError("请提供非空篇目列表")
    result = {}
    for row in data:
        key = row["id"]
        if not present(key) or key != key.strip() or key in result:
            raise ValueError(f"篇号缺失或重复 {key}，请包含部名并先核对异文")
        result[key] = row
    return result


def _words(text):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())


def pairs(data):
    """Flag likely misplaced reference texts without choosing which one to keep."""
    rows = _rows(data)
    exact, numbered = defaultdict(list), defaultdict(list)
    alerts = []
    tokens = {}
    for key, row in rows.items():
        if not present(row["zh"]):
            raise ValueError(f"{key} 缺中文")
        if not isinstance(row["fr"], str):
            raise ValueError(f"{key} 法文须为字符串")
        if not present(row["fr"]):
            alerts.append({"reason": "缺法文", "ids": [key]})
            continue
        words = _words(row["fr"])
        if not words:
            raise ValueError(f"{key} 无可核对的法文词句")
        tokens[key] = words
        exact[tuple(words)].append(key)
        suffix = re.search(r"[0-9]+$", key)
        if suffix:
            numbered[int(suffix[0])].append(key)

    for ids in exact.values():
        if len(ids) < 2:
            continue
        sources = {tuple(_words(rows[k]["zh"])) for k in ids}
        reason = "疑似重复收录" if len(sources) == 1 else "不同中文共用法文"
        alerts.append({"reason": reason, "ids": ids})
    # Only compare matching serial numbers across sections. The cutoff is a
    # triage heuristic, never a verdict on fidelity or the canonical version.
    for ids in numbered.values():
        for a, b in combinations(ids, 2):
            if tokens[a] == tokens[b]:
                continue
            ratio = SequenceMatcher(None, tokens[a], tokens[b], autojunk=False).ratio()
            if ratio >= 0.70:
                alerts.append({"reason": "同号法文近似", "ids": [a, b], "similarity": round(ratio, 3)})
    return {"count": len(rows), "manifest_sha256": digest(data), "alerts": alerts,
            "review_ids": sorted({key for alert in alerts for key in alert["ids"]})}


def _pending(ids, locations):
    if not isinstance(locations, list):
        raise ValueError("pending 须逐项列出待核位置")
    found = defaultdict(list)
    for loc in locations:
        if not present(loc):
            raise ValueError("待核位置缺失")
        key = loc
        while key not in ids:
            key, dot, part = key.rpartition(".")
            if not dot or not re.fullmatch(r"(?:P|J)?[0-9]+", part):
                raise ValueError(f"未知待核位置 {loc}")
        found[key].append(loc)
    return found


def _vote(raw):
    if not isinstance(raw, list) or len(raw) != 2 or any(
            v not in ("a", "b", "tie", "unknown") for v in raw):
        raise ValueError("两票须已还原版本，填 a、b、tie 或 unknown")
    return raw[0] if raw[0] == raw[1] else "split"


def calibrate(data):
    """Summarize one genre at a time. Missing ratings never become zero or a win."""
    rows = _rows(data["rows"])
    pending = _pending(rows, data["pending"])
    reasons = defaultdict(list)
    counts = {role: Counter() for role in ("bilingual", "general", "informed")}
    totals = {"a": [], "b": []}
    individual = {"a": [], "b": []}
    for key, row in rows.items():
        marks = row["scores"]
        if not isinstance(marks, list) or len(marks) != 2:
            raise ValueError(f"{key} 须列出两稿各两次独立百分制分数")
        for pair in marks:
            if not isinstance(pair, list) or len(pair) != 2 or any(
                    x is not None and (type(x) not in (int, float) or not 0 <= x <= 100) for x in pair):
                raise ValueError(f"{key} 分数无效")
        for name, pair in zip(individual, marks):
            if None not in pair:
                individual[name].append(sum(pair) / 2)
        if any(None in pair for pair in marks):
            reasons[key].append("缺确定分数")
        else:
            for name, pair in zip(totals, marks):
                totals[name].append(sum(pair) / 2)
        if key in pending:
            reasons[key].append("待核位置 " + "、".join(pending[key]))
        bilingual = _vote(row["bilingual"])
        counts["bilingual"][bilingual] += 1
        if bilingual in ("split", "unknown"):
            reasons[key].append("双语判断有分歧或待核")
        if marks == [[100, 100], [100, 100]] and bilingual in ("a", "b"):
            reasons[key].append("同为满分仍有偏好")
        gates = row["eligible"]
        if not isinstance(gates, list) or len(gates) != 2 or not all(type(v) is bool for v in gates):
            raise ValueError(f"{key} 须分别提供两稿的阅读准入结果")
        if any(passed and any(x is not None and x < 80 for x in pair)
               for passed, pair in zip(gates, marks)):
            raise ValueError(f"{key} 总分不足 80 却列为准入")
        if any(not passed and None not in pair and min(pair) >= 80 for passed, pair in zip(gates, marks)):
            reasons[key].append("总分达线但未准入")
        for role in ("general", "informed"):
            if not all(gates) or any(None in pair for pair in marks):
                verdict = "not_compared"
            elif key in pending or row.get(role) is None:
                verdict = "unknown"
            else:
                verdict = _vote(row[role])
                if verdict in ("a", "b") and bilingual in ("a", "b") and verdict != bilingual:
                    reasons[key].append(f"{role} 与双语偏好相反")
            counts[role][verdict] += 1
            if verdict in ("split", "unknown"):
                reasons[key].append(f"{role} 分歧或待核")

    def distribution(groups):
        return {name: {"n": len(values), "perfect": values.count(100),
                       "mean": round(sum(values) / len(values), 2) if values else None}
                for name, values in groups.items()}

    return {"count": len(rows), "input_sha256": digest(data),
            "individual_scores": distribution(individual), "paired_scores": distribution(totals),
            "preferences": counts, "human_review": dict(reasons)}
