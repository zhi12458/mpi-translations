"""Check a local MITRA comparison log. Text alignment cannot establish semantic influence."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from review_fr import version_data
from source_fr import present, read


def _locate(text, fragment, label):
    start = text.find(fragment)
    if start < 0 or text.find(fragment, start + 1) >= 0:
        raise ValueError(f"{label} 无法唯一定位，请逐字摘录并补足上下文")
    return start, start + len(fragment)


def _entry(entry, units, label):
    fields = ("zh", "mitra", "quote", "before", "after", "decision", "reason")
    if not isinstance(entry, dict) or not all(present(entry.get(f)) for f in fields):
        raise ValueError(f"{label} 缺少中文、参考原文、引句、前后原句、取舍或理由")
    ids = entry.get("ids")
    if not isinstance(ids, list) or not ids or not all(present(k) and k in units for k in ids):
        raise ValueError(f"{label} 缺少有效的语义编号")
    paragraph, first = ids[0].split(".")
    if ids != [f"{paragraph}.{int(first) + i}" for i in range(len(ids))]:
        raise ValueError(f"{label} 语义单元须在同段内连续排列")
    if entry["zh"] != "".join(units[k] for k in ids):
        raise ValueError(f"{label} 中文与所列语义单元不符")

    before, after, quote = entry["before"], entry["after"], entry["quote"]
    _locate(entry["mitra"], quote, f"{label} MITRA 引句")
    if before == after:
        allowed = ("reject",)
    elif after == quote:
        allowed = ("adopt",)
    else:
        allowed = ("partial", "independent")
    if entry["decision"] not in allowed:
        raise ValueError(f"{label} 取舍与改动不符，请核查 {' / '.join(allowed)}")
    return paragraph


def check(job, base, candidate, log):
    for name in (base, candidate):
        if Path(name).name != name or name in ("", ".", ".."):
            raise ValueError("版本名应为单层目录名")
    a, b = version_data(job, base), version_data(job, candidate)
    binding = {"source_sha256": a["source_sha256"],
               "base_target_sha256": a["scope"]["target_sha256"],
               "candidate_target_sha256": b["scope"]["target_sha256"]}
    if (not isinstance(log, dict) or a["source_sha256"] != b["source_sha256"]
            or any(log.get(k) != v for k, v in binding.items())):
        raise ValueError("定版中文或两版法语正文摘要不符")
    entries = log.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("使用 MITRA 时须提供逐处取舍记录")

    original = {r["id"]: r["fr"] for r in a["rows"]}
    revised = {r["id"]: r["fr"] for r in b["rows"]}
    spans = {p: [] for p in original}
    for n, entry in enumerate(entries, 1):
        label = f"第 {n} 条"
        p = _entry(entry, a["scope"]["units"], label)
        old = _locate(original[p], entry["before"], f"{label} {p} 基线")
        new = _locate(revised[p], entry["after"], f"{label} {p} 候选")
        if original[p] == revised[p] and old != new:
            raise ValueError(f"{label} {p} 全段未改，不能移动片段边界登记为改动")
        spans[p].append((old, new))

    # Check every gap, including both ends and paragraphs without entries.
    for p, pairs in spans.items():
        left = right = 0
        for (i, end_i), (j, end_j) in sorted(pairs):
            if i < left or j < right:
                raise ValueError(f"{p} 记录重叠或换序")
            if original[p][left:i] != revised[p][right:j]:
                raise ValueError(f"{p} 存在未登记的改动")
            left, right = end_i, end_j
        if original[p][left:] != revised[p][right:]:
            raise ValueError(f"{p} 存在未登记的改动")
    return {**binding, "entries": len(entries), "decisions": Counter(e["decision"] for e in entries)}


def main():
    parser = argparse.ArgumentParser(description="只读核查 MITRA 参考及两版法语差异")
    parser.add_argument("job", type=Path)
    parser.add_argument("base")
    parser.add_argument("candidate")
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    try:
        result = check(args.job, args.base, args.candidate, read(args.log))
    except (KeyError, TypeError, AttributeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
