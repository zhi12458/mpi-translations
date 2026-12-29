"""Reconcile sealed feedback for one French draft. Never score or approve a text."""
from __future__ import annotations

from review_fr import READERS, audit, version_data
from source_fr import digest, present, read


def _items(data, key):
    if not isinstance(data.get(key), list):
        raise ValueError(f"缺少 {key} 列表")
    return data[key]


def _reader_signals(role, response, rows):
    if not present(response.get("understanding")):
        raise ValueError(f"{role} 缺少实际理解")
    seen = set()
    for i, obs in enumerate(_items(response, "observations"), 1):
        pos, quote, risk = (obs.get(k) for k in ("position", "excerpt", "risk"))
        if (type(pos) is not int or not 1 <= pos <= len(rows) or not present(quote)
                or quote not in rows[pos - 1]["fr"] or not present(obs.get("comment"))
                or risk not in ("obstacle", "préférence", "réussite")):
            raise ValueError(f"{role} 第 {i} 条缺少本段原句、实际读法或分类")
        seen.add(pos)
        # A reader can label a genuine misunderstanding as a preference.
        if risk != "réussite":
            yield f"{role}.{i}", {**obs, "id": rows[pos - 1]["id"]}
    if any(r["kind"] == "title" and i not in seen for i, r in enumerate(rows, 1)):
        raise ValueError(f"{role} 缺少标题初读记录")


def _signals(state, basis, responses, comparison):
    rows, scope = state["rows"], state["scope"]
    pairs = {r["id"]: (r["fr"], b) for r, b in zip(rows, responses["back"], strict=True)}
    signals = {}
    watch = _items(basis, "term_watch") if "term_watch" in basis else []
    for i, entry in enumerate(watch, 1):
        unit = entry["unit"]
        if unit not in scope["units"] or not all(present(entry.get(k)) for k in ("term", "source")):
            raise ValueError(f"术语复查第 {i} 条缺少原文单元、词目或来源")
        signals[f"term.{i}"] = {**entry, "id": unit.rpartition(".")[0]}
    if (comparison.get("target_sha256") != scope["target_sha256"]
            or comparison.get("back_sha256") != digest(responses["back"])
            or comparison.get("coverage") != scope["paragraphs"]):
        raise ValueError("差异核对须覆盖同版法文和实际盲回译全文")
    for i, note in enumerate(_items(comparison, "delta"), 1):
        pid, fr, back = (note.get(k) for k in ("id", "fr_quote", "back"))
        unit = note.get("unit")
        if (unit not in scope["units"] or unit.rpartition(".")[0] != pid
                or pid not in pairs or not present(fr) or fr not in pairs[pid][0]
                or not present(back) or back not in pairs[pid][1] or not present(note.get("why"))):
            raise ValueError(f"差异第 {i} 条须定位单元、引用本段法文和回译原字并说明差异")
        signals[f"delta.{i}"] = note
    for i, entry in enumerate(_items(comparison, "blockers"), 1):
        ref = entry.get("ref")
        if ref not in signals or not ref.startswith("delta.") or not present(entry.get("why")):
            raise ValueError("关键争议须关联具体差异并保留原判")
        signals[f"blocker.{i}"] = {**entry, "id": signals[ref]["id"]}
    for role in READERS:
        signals.update(_reader_signals(role, responses[role], rows))
    return signals


def _adjudicate(state, signals, decisions):
    groups = {u: g["fr"].strip() for g in state["translation"]["groups"] for u in g["ids"]}
    pending = set(signals)
    for d in decisions:
        unit, quote, action = (d.get(k) for k in ("unit", "fr_quote", "action"))
        if (unit not in groups or not present(quote) or quote not in groups[unit]
                or not all(present(d.get(k)) for k in ("meaning", "reading", "reason"))
                or action not in ("保留", "仅回译偏差", "修订", "待裁定")):
            raise ValueError(f"{unit} 缺少中法原句定位、原义、实际读法、取舍或理由")
        refs = _items(d, "refs")
        if not refs:
            raise ValueError(f"{unit} 未关联原始意见")
        sources = {ref.partition(".")[0] for ref in refs}
        if action == "仅回译偏差" and ("delta" not in sources or sources.intersection(READERS)):
            raise ValueError("仅回译偏差须有回译差异，读者意见需另判")
        for ref in refs:
            if ref not in pending:
                raise ValueError(f"{ref} 未知或重复处理的意见")
            entry = signals[ref]
            if entry["id"] != unit.rpartition(".")[0] or entry.get("unit", unit) != unit:
                raise ValueError(f"{ref} 裁定与原意见位置不同")
            original = entry.get("excerpt") if ref.partition(".")[0] in READERS else entry.get("fr_quote")
            if original and quote not in original and original not in quote:
                raise ValueError(f"{ref} 裁定引句与原评引句不对应")
            if ref.startswith("blocker."):
                if entry["ref"] not in refs:
                    raise ValueError(f"{ref} 关键争议须与 {entry['ref']} 一同裁定")
                if action in ("保留", "仅回译偏差") and not present(d.get("counterevidence")):
                    raise ValueError(f"{ref} 改判须给出独立复核依据")
            pending.remove(ref)
    return [ref for ref in signals if ref in pending]


def feedback(job, version, directories, comparison, adjudication=None):
    """Map issues to their actual sources. V2 eligibility is only for starting reading."""
    state = version_data(job, version)
    records = audit(job, directories, version)
    roles = [r["role"] for r in records]
    if sorted(roles) != sorted(("recheck", "back", *READERS)):
        raise ValueError("需提供同版复审、盲回译和两类阅读各一份记录")
    modes = {r["identity"]["mode"] for r in records}
    if len(modes) != 1:
        raise ValueError("不能混用模拟与真实记录")
    responses = {role: read(d / "response.json") for role, d in zip(roles, directories, strict=True)}
    coverage = _items(responses["recheck"], "coverage")
    if sorted(coverage) != sorted(state["scope"]["paragraphs"]):
        raise ValueError("复审未覆盖全文")
    signals = _signals(state, read(job / "basis.json"), responses, comparison)
    # Reader receipts include the V2 report hash. Version includes the terminology basis.
    binding = {"version_sha256": state["version_sha256"],
               "report_sha256": read(job / version / "review.json")["report_sha256"],
               "receipts": {r["role"]: digest(r) for r in records},
               "comparison_sha256": digest(comparison)}
    key = digest(binding)
    decisions, reader_review = [], {}
    if adjudication is not None:
        if adjudication.get("binding_sha256") != key:
            raise ValueError("裁定与本版术语、复审、回译或读者证据不符")
        decisions = _items(adjudication, "decisions")
        reader_review = adjudication.get("reader_review", {})
        if not isinstance(reader_review, dict) or set(reader_review) - set(READERS):
            raise ValueError("整份原评核对按 general、informed 分列")
    pending = _adjudicate(state, signals, decisions)
    pending.extend(role + ".full" for role in READERS if not present(reader_review.get(role)))
    unresolved = [d for d in decisions if d["action"] in ("修订", "待裁定")]
    clear = adjudication is not None and not pending and not unresolved and modes == {"observed"}
    return {"binding": binding, "binding_sha256": key, "mode": records[0]["identity"]["mode"],
            "target_sha256": state["scope"]["target_sha256"], "signals": signals,
            "readers": {role: responses[role] for role in READERS}, "reader_review": reader_review,
            "decisions": decisions, "pending": pending, "unresolved": unresolved,
            "feedback_clear": clear,
            "status": "反馈已核对，仍需核验其他流程及人工审定" if clear else "工作稿，反馈未结或仅为模拟"}
