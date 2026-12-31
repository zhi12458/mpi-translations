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


def _changed_rows(draft, polished):
    if any(draft[k] != polished[k] for k in ("source_sha256", "basis_sha256")):
        raise ValueError("润色前后原文或术语依据不同")
    changed = {}
    for a, b in zip(draft["rows"], polished["rows"], strict=True):
        if (a["id"], a["zh"]) != (b["id"], b["zh"]):
            raise ValueError("原段无法对齐")
        if a["fr"] != b["fr"]:
            changed[a["id"]] = (a, b)
    return changed


def _spans(before, after):
    """Map each visible edit to half-open character ranges, preserving whitespace."""
    def split(text):
        tokens = list(re.finditer(r"\w+|\s+|[^\w\s]", text))
        return [t[0] for t in tokens], [t.start() for t in tokens] + [len(text)]
    a, ai = split(before)
    b, bi = split(after)
    return [{"before": [ai[i], ai[j]], "after": [bi[k], bi[l]]}
            for op, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
            if op != "equal"]


def polish_diff(draft, polished):
    """Keep one row per paragraph. The coordinator may group related positions."""
    rows = []
    for key, (a, b) in _changed_rows(draft, polished).items():
        row = dict(id=key, zh=a["zh"], before=a["fr"], after=b["fr"])
        spans = _spans(row["before"], row["after"])
        blank = dict(gain="", scope="", verdict="待核")
        if len(spans) == 1:
            row.update(blank)
        else:
            row.update(spans=spans, changes=[])
            for n, span in enumerate(spans, 1):
                change = dict(parts=[n], zh=row["zh"], **blank)
                for field, (i, j) in span.items():
                    change[field] = row[field][max(0, i - 25):j + 25]
                row["changes"].append(change)
        rows.append(row)
    return rows


def _covers(text, quote, start, end):
    # An insertion has an empty range on one side. Its quote must touch the seam.
    pos = text.find(quote, max(0, end - len(quote)))
    return 0 <= pos <= start


def _check_note(key, note, a, b, spans):
    for field, text in (("zh", a["zh"]), ("before", a["fr"]), ("after", b["fr"])):
        quote = note.get(field)
        if not present(quote) or quote not in text:
            raise ValueError(f"{key} 缺少原句证据 {field}")
        if spans and field != "zh" and not _covers(text, quote, min(s[field][0] for s in spans),
                                                   max(s[field][1] for s in spans)):
            raise ValueError(f"{key} 引文没有覆盖所列位置 {field}")
    if not present(note.get("gain")) or not present(note.get("scope")):
        raise ValueError(f"{key} 缺少收益或范围依据")
    if note.get("verdict") not in ("保留修改", "恢复原译", "待核"):
        raise ValueError(f"{key} 取舍未知")
    return note["verdict"] != "保留修改"


def polish_changes(draft, polished, notes):
    """Validate evidence against the actual versions, not worksheet annotations."""
    changed = _changed_rows(draft, polished)
    entries = _rows(notes) if notes != [] else {}
    if entries.keys() != changed.keys():
        raise ValueError(f"改动说明与实际段落不符 {sorted(entries.keys() ^ changed.keys())}")
    pending, paragraph_only = {}, []
    for key, note in entries.items():
        a, b = changed[key]
        spans = _spans(a["fr"], b["fr"])
        if "changes" not in note and "spans" not in note:
            if len(spans) > 1:
                # Older worksheets are readable, but cannot clear individual changes.
                _check_note(key, note, a, b, [])
                paragraph_only.append(key)
                pending[key] = list(range(1, len(spans) + 1))
            elif _check_note(key, note, a, b, spans):
                pending[key] = [1]
            continue
        if (note.get("spans") != spans or note.get("before") != a["fr"]
                or note.get("after") != b["fr"] or note.get("zh") != a["zh"]):
            raise ValueError(f"{key} 改动位置与版本不符")
        if not isinstance(note.get("changes"), list):
            raise ValueError(f"{key} 缺少分项")
        remaining = set(range(1, len(spans) + 1))
        for item in note["changes"]:
            parts = item.get("parts")
            if not isinstance(parts, list) or not parts:
                raise ValueError(f"{key} 缺少位置")
            for n in parts:
                if type(n) is not int or n not in remaining:
                    raise ValueError(f"{key} 位置重复或越界 {n}")
                remaining.remove(n)
            if _check_note(key, item, a, b, [spans[n - 1] for n in parts]):
                pending.setdefault(key, []).extend(parts)
        if remaining:
            raise ValueError(f"{key} 漏核位置 {sorted(remaining)}")
    return {"changed": list(changed), "pending": list(pending), "pending_parts": pending,
            "paragraph_only": paragraph_only, "input_sha256": digest([draft, polished, notes])}


def reader_panel(ballots):
    """One article and audience, decoded into the same three version names."""
    if not isinstance(ballots, list) or len(ballots) != 3:
        raise ValueError("每篇每类读者须三轮")
    versions = ballots[0]["order"]
    if (not isinstance(versions, list) or len(versions) != 3 or not all(map(present, versions))
            or len(set(versions)) != 3 or "tie" in versions):
        raise ValueError("须三种不同版本")
    sessions, totals, flags = set(), defaultdict(list), []
    for ballot in ballots:
        sid, order = ballot["session"], ballot["order"]
        if not present(sid) or sid != sid.strip() or sid in sessions:
            raise ValueError("缺少独立会话")
        sessions.add(sid)
        if not isinstance(order, list) or len(order) != 3 or set(order) != set(versions):
            raise ValueError("版本不齐")
        for field in ("scores", "full", "body"):
            if not isinstance(ballot[field], dict) or set(ballot[field]) != set(versions):
                raise ValueError(f"{field} 错码或缺票")
        for v in versions:
            scores = ballot["scores"][v]
            if not isinstance(scores, list) or len(scores) != 5 or any(
                    type(s) is not int or not 1 <= s <= 5 for s in scores):
                raise ValueError("五项须各为 1 至 5 分")
            totals[v].append(sum(scores))
        for field in ("full", "body"):
            ranks = ballot[field].values()
            if any(type(i) is not int or not 1 <= i <= 3 for i in ranks) or min(ranks) != 1:
                raise ValueError("名次无效")
    if any(len(set(column)) != 3 for column in zip(*(b["order"] for b in ballots))):
        raise ValueError("三轮须轮换位置")
    for v, scores in totals.items():
        if scores.count(25) >= 2:
            flags.append(f"{v} 多轮满分，复查最费力处")
    pairs_out = []
    for a, b in combinations(versions, 2):
        row = {"versions": [a, b]}
        for field in ("full", "body"):
            votes = Counter("tie" if t[field][a] == t[field][b] else
                            min((a, b), key=t[field].get) for t in ballots)
            row[field] = dict(votes)
        gaps = [x-y for x, y in zip(totals[a], totals[b])]
        if min(gaps) < 0 < max(gaps):
            flags.append(f"{a} / {b} 不同评审的分差方向相反")
        row["mean_gap"] = round(sum(gaps)/3, 2)
        row["leave_one_out"] = [(sum(gaps)-g)/2 for g in gaps]
        if any(g == 0 and t["full"][a] != t["full"][b] for g, t in zip(gaps, ballots)):
            flags.append(f"{a} / {b} 同分仍有偏好")
        pairs_out.append(row)
    return {"totals": totals, "pairs": pairs_out, "review": flags, "input_sha256": digest(ballots)}
