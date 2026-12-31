"""Trace every major reader comment to this comparison's bilingual adjudication."""

import argparse
import json
import re
from pathlib import Path

import history_ja
import scoring
from official import encode, load, sha
from reader_outcomes import READERS, evidence, required
from workflow import score_rows


def _source(root, version):
    folder = root / "versions" / version
    goals = load(folder / "review-goals.json")
    baseline = goals["baseline"]
    names = [baseline, *goals.get("intermediate", []), version]
    prior = folder.parent / baseline / "history.json"
    history = history_ja.compare(
        root, names, load(folder / "ledger.json"),
        prior_history=load(prior) if prior.exists() else None,
    )
    if not history.get("adjudicator") or history != load(folder / "history.json"):
        raise ValueError("须先完成独立跨版裁决并核实本轮记录")
    readers = {}
    for name in names:
        path = folder.parent / name
        # An intermediate revision may have failed bilingual review before reading.
        if name in (baseline, version) or any((path / (k + ".json")).exists() for k in READERS):
            readers[name] = evidence(root, name)
    joins = scoring.make_scope(score_rows(root, load(folder / "target.json")))["joins"]
    return history, readers, joins


def _build(history, readers):
    rows = []
    for name, result in readers.items():
        for n, issue in enumerate(result["issues"], 1):
            if issue["severity"] == "major":
                # The same reader may submit two comments under the same neutral ID.
                rows.append(dict(issue, version=name, index=n,
                                 reported_paragraph=issue.get("reported_paragraph", issue["paragraph"]),
                                 topic="", kind="", cases=[], disposition="", rationale=""))
    return dict(history_sha256=sha(encode(history)),
                evidence_sha256={k: sha(encode(v)) for k, v in readers.items()}, rows=rows)


def template(root, version):
    history, readers, _ = _source(Path(root), version)
    return _build(history, readers)


def _overlap(text, excerpt, citation):
    """Find intersecting literal passages, ignoring ruby and editorial ellipses."""
    parts = re.split(r"…+|\.{3,}", re.sub(r"〔[^〕]+〕", "", excerpt))
    for part in parts:
        if part.strip():
            for a in re.finditer(re.escape(part.strip()), text):
                for b in re.finditer(re.escape(citation), text):
                    if max(a.start(), b.start()) < min(a.end(), b.end()):
                        return True
    return False


def verify(root, version, doc=None):
    """Recheck both editions and return coverage, not a replacement score or reading result."""
    root = Path(root)
    history, readers, joins = _source(root, version)
    expected = _build(history, readers)
    if doc is None:
        doc = load(root / "versions" / version / "reader-review.json")
    for key in ("history_sha256", "evidence_sha256"):
        if doc.get(key) != expected[key]:
            raise ValueError("读者反馈或跨版裁决已变化 " + key)
    rows = doc.get("rows")
    if not isinstance(rows, list) or len(rows) != len(expected["rows"]):
        raise ValueError("须逐条覆盖各版重要阅读意见")
    cases = {c["key"]: c for c in history["cases"]}
    texts = {name: {r["id"]: r["ja"] for r in load(root / "versions" / name / "target.json")}
             for name in readers}
    result = dict(expected, rows=[], open=[], pending=[], current_major=[])
    for row, source in zip(rows, expected["rows"], strict=True):
        tag = f'{source["version"]}/{source["reader"]}/{source["id"]}#{source["index"]}'
        if any(row.get(k) != v for k, v in source.items()
               if k not in ("topic", "kind", "cases", "disposition", "rationale")):
            raise ValueError(f"{tag} 重要意见缺失、错序或被改写")
        for field in ("topic", "rationale"):
            required(row, field)
        if row.get("kind") not in ("gap", "misread", "risk", "unclear"):
            raise ValueError(f"{tag} 请区分理解缺口、误读、预判风险和证据不足")
        state = row.get("disposition")
        if state not in ("resolved", "open", "pending"):
            raise ValueError(f"{tag} 缺少处理状态")
        keys = row.get("cases")
        if (not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys)
                or len(keys) != len(set(keys))):
            raise ValueError(f"{tag} 须关联本轮裁决，不可缺漏或重复")
        paragraph = texts[row["version"]][row["paragraph"]]
        anchor = required(row, "anchor") if "anchor" in row else ""
        if anchor and anchor not in paragraph:
            raise ValueError(f"{tag} 另引的原句不在该版该段")
        linked = []
        for key in keys:
            if key not in cases:
                raise ValueError(f"{tag} 未知裁决 {key}")
            case = cases[key]
            unit, item = case["unit"], case["item"]
            if item == "R5":
                locations = joins[unit][::2]
            else:
                locations = [unit if item == "R6" else unit.rsplit(".", 1)[0]]
            if row["paragraph"] not in locations:
                raise ValueError(f"{tag} {key} 与读者引文所在段不符")
            citation = case["versions"][row["version"]][1]
            if (citation and item != "R5"
                    and not _overlap(paragraph, row.get("ja") or "", citation)
                    and not (anchor and _overlap(paragraph, anchor, citation))):
                raise ValueError(f"{tag} {key} 同段引句不相交，请核对单元或补充 anchor 和理由")
            decision = case["review"]["decision"]
            if state == "resolved" and decision not in ("-", "P"):
                raise ValueError(f"{tag} {key} 末版仍有偏差或待核，不能关闭")
            linked.append(dict(key=key, unit=unit, item=item, decision=decision,
                               quote=citation, reason=case["review"]["reason"]))
        if state != "resolved":
            result[state].append(tag)
        if row["version"] == version:
            result["current_major"].append(tag)
        result["rows"].append(dict(row, linked=linked))
    result["passed"] = not (result["open"] or result["pending"] or result["current_major"])
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("version")
    opts = cli.add_mutually_exclusive_group()
    opts.add_argument("--template", action="store_true")
    opts.add_argument("--require-pass", action="store_true")
    args = cli.parse_args()
    try:
        result = (template if args.template else verify)(args.root, args.version)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.require_pass and not result["passed"]:
        raise SystemExit(1)
