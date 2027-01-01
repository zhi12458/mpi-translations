#!/usr/bin/env python3
"""Offline spelling and ruby concordance for one or more Japanese chapters."""

import argparse
import hashlib
import html
import json
import re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path


def cell(value):
    return html.escape(str(value), quote=False).replace("|", r"\|").replace("\n", " / ")


def joined(items):
    return "、".join(items) or "—"


_NUMBER = re.compile(r"^第\s*[\d一二三四五六七八九十百千零〇两兩]+\s*(?:[课課篇]|[单單]元)[\s：:、.．]*")
_WORK = re.compile(r"《([^《》]+)》")


def title_checks(source, terms):
    """Look up whole titles separately from the words inside them. Never infer approval."""
    result = []
    for row in source:
        text = row.get("zh", "").strip()
        role = row.get("role")
        # Keep embedded work names inside a longer title, e.g. 《…》的修行.
        heading = role in ("subtitle", "h1", "h2", "h3")
        numbered = _NUMBER.match(text) and (heading or not re.search(r"[。！？；]", text))
        if role in ("title", "subtitle") or numbered or (heading and ("《" in text or text.endswith("篇"))):
            titles = [text]
        else:
            titles = dict.fromkeys(m.group() for m in _WORK.finditer(text))
        for title in titles:
            name = _NUMBER.sub("", title).strip()
            wrapped = _WORK.fullmatch(name)
            if wrapped:
                name = wrapped[1].strip()
            if not name:
                continue
            exact, partial = [], []
            for t in terms:
                key = t["zh"].strip()
                if not key or ("ids" in t and row["id"] not in t["ids"]):
                    continue
                if key in (title, name, f"《{name}》"):
                    exact.append(t)
                elif key in name:
                    partial.append(t)
            names = list(dict.fromkeys(
                s.strip() for t in exact for s in t["ja"].splitlines() if s.strip()
            ))
            if exact:
                status = "整题命中" if names else "整题译名空缺"
            else:
                status = "仅局部命中" if partial else "整题未命中"
            result.append(dict(id=row["id"], zh=name, status=status, ja=names,
                               rows=[t["row"] for t in exact or partial if "row" in t]))
    return result


def candidates(term):
    names = [s.strip() for s in term["ja"].splitlines()]
    sounds = [s.strip() for s in term["reading"].splitlines()]
    if len(names) != len(sounds):
        sounds = [""] * len(names)  # Never guess a partial mapping.
    return [(name, sound) for name, sound in zip(names, sounds) if name]


def hits(rows, word):
    return [(r["id"], r["ja"].count(word)) for r in rows if word in r["ja"]]


def locations(matches):
    return joined(pid if n == 1 else f"{pid}×{n}" for pid, n in matches)


def annotations(rows, approved, label, errors, notes):
    marks = defaultdict(list)
    for row in rows:
        pid, text = row["id"], row["ja"]
        spans = []
        for mark in row.get("ruby", []):
            name, sound = mark["base"], mark["reading"]
            start = text.find(name)
            desc = f"{label} {pid}　{name}（{sound}）"
            if (
                start < 0
                or not name.strip()
                or not sound.strip()
                or re.search(r"[\r\n\t]", name + sound)
            ):
                errors.append(desc + "　注音内容无效或原词不在本段。")
                continue
            end = start + len(name)
            if any(start < right and end > left for left, right in spans):
                errors.append(desc + "　与本段另一处注音重叠。")
            spans.append((start, end))
            marks[name].append((pid, sound))
            choices = approved.get(name, [])
            sounds = {v for _, v in choices}
            if not choices or "" in sounds:
                notes.append(desc + "　命中表中缺少该整词的完整读音依据，请核实出处。")
            elif sound not in sounds:
                expected = joined(f"第{n}行 {v}" for n, v in choices)
                errors.append(f"{desc}　读音与审定表不符，表中为{expected}。")
            elif len(sounds) > 1:
                notes.append(desc + "　表中同形词有多个读音，请确认适用义项。")
            for longer in approved:
                if name == longer or name not in longer:
                    continue
                # Inspect the exact occurrence Word will mark, not another identical string.
                if any(text.startswith(longer, i) for i in range(max(0, end - len(longer)), start + 1)):
                    notes.append(f"{desc}　可能并非整词注音，请核对较长词形“{longer}”。")
    return marks


def body(row):
    return "\n".join(line for line in row["ja"].splitlines() if not line.startswith("（訳注）"))


def lost_terms(terms, old, rows, label):
    """Flag a drop in non-overlapping approved forms within a source paragraph."""
    if [(r["id"], r["zh"]) for r in old] != [(r["id"], r["zh"]) for r in rows]:
        raise ValueError(f"{label} 前后版本的中文、段号或顺序不一致")

    aligned = {r["id"]: (r["zh"], body(prior), body(r), r["ja"]) for prior, r in zip(old, rows)}
    for term in terms:
        names = {name for name, _ in candidates(term)}
        zh = term["zh"].strip()
        if not names or not zh:
            continue
        # A longer alternative wins at the same start. findall consumes its whole span.
        forms = re.compile("|".join(map(re.escape, sorted(names, key=len, reverse=True))))
        for pid in term["ids"]:
            source, before, after, visible = aligned[pid]
            if zh not in source:
                continue
            was, now = forms.findall(before), forms.findall(after)
            if len(now) >= len(was):
                continue
            detail = f"前版正文“{joined(dict.fromkeys(was))}”"
            if not now:
                detail += "，本版只在译注中出现" if forms.search(visible) else "，本版未见"
            elif set(was) != set(now):
                detail += f"，本版正文“{joined(dict.fromkeys(now))}”"
            yield (
                f"{label} {pid}　术语表第{term['row']}行“{zh}”　"
                f"{detail}。正文合计 {len(was)} → {len(now)} 处。"
            )


def _shared_phrase(quote, text):
    """Keep exact compounds, or a longer common stem when inflected endings differ."""
    if quote in text and re.search(r"[\u4e00-\u9fff]{2}", quote):
        return quote
    match = SequenceMatcher(None, quote, text, autojunk=False).find_longest_match()
    part = quote[match.a:match.a + match.size].strip("。、「」")
    if len(part) >= 6 and len(re.findall(r"[\u4e00-\u9fff]", part)) >= 3:
        return part


def revision_notes(root, previous, version, prior, rows):
    """Compare literal quotes, not presumed meaning or editorial acceptance."""
    versions = root / "versions"
    if not (versions / previous / "score.json").is_file():
        return
    from workflow import checked_score

    before = {r["id"]: body(r) for r in prior}
    after = {r["id"]: body(r) for r in rows}
    try:
        old = checked_score(root, previous, prior, require_eligible=False)
        current = {}
        if (versions / version / "score.json").is_file():
            try:
                current = checked_score(root, version, rows, require_eligible=False)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                yield "本版评分证据未能核实，跳过建议文字复查。"
        decisions = versions / previous / "gpt-compare/output.json"
        if decisions.is_file():
            results = json.loads(decisions.read_bytes())["decisions"]
            raw = json.loads((decisions.parent.parent / "gpt-score/output.json").read_bytes())
            for item in results:
                if item["source"] != "评分" or not item["action"].startswith("保留"):
                    continue
                finding = raw["issues"][item["index"] - 1]
                quote = finding["ja_quote"]
                if not quote or not finding["item"].startswith("R"):
                    continue
                pid = finding["unit"].split(".")[0]
                if pid in before and quote in before[pid] and quote not in after[pid]:
                    yield (f"{finding['unit']}　上版独立裁决建议保留的引句已改变“{quote}”。"
                           "请核对是否为必要联动或另有证据。")
        shared = defaultdict(set)
        for item in old["issues"]:
            q = item["ja_quote"]
            anchors = re.findall(r"(?=([\u4e00-\u9fff]{2}))", item["zh"])
            for pid in item["paragraphs"]:
                if not q or q not in before[pid] or q in after[pid]:
                    continue
                for new in current.get("issues", []):
                    if pid in new["paragraphs"] and q in new["suggestion"]:
                        yield (f"{pid}　{version} {new['root']} 建议中重现 "
                               f"{previous} {item['root']} 评议过的原句“{q}”。")
                for row in rows:
                    other = row["id"]
                    if other == pid or not any(a in row["zh"] for a in anchors):
                        continue
                    part = _shared_phrase(q, after[other])
                    if part and part in before[other] and part not in after[pid]:
                        shared[item["root"], part, other].add(pid)
        for (issue, part, other), changed in shared.items():
            yield f"{previous} {issue}　{joined(sorted(changed))} 已改，{other} 仍有“{part}”。请联查义项。"

        # Before current review, a literal reversion can already be seen two editions apart.
        first = old.get("previous_version")
        if first and first not in (".", "..") and Path(first).name == first:
            earlier = json.loads((versions / first / "target.json").read_bytes())
            baseline = checked_score(root, first, earlier, require_eligible=False)
            if (old["previous_sha256"] != baseline["target_sha256"]
                    or old["scope_sha256"] != baseline["scope_sha256"]):
                raise ValueError("Revision chain changed")
            original = {r["id"]: body(r) for r in earlier}
            for item in baseline["issues"]:
                q = item["ja_quote"]
                for pid in item["paragraphs"]:
                    if q and q in original[pid] and q not in before[pid] and q in after[pid]:
                        yield f"{pid}　正文重新出现 {first} {item['root']} 评议过的原句“{q}”。"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        yield "评分版本或证据未能核实，相关措辞复查不完整。"


def draft_questions(root, rows):
    notes = []
    for name in ("codex/draft", "codex/polish", "omp/draft", "omp/polish"):
        path = root / name / "output.json"
        if path.is_file():
            notes.extend(json.loads(path.read_bytes()).get("notes", []))
    by_note = defaultdict(dict)
    ids = {x["id"] for x in rows}
    for entry in notes:
        if not isinstance(entry, dict) or not str(entry.get("note", "")).strip():
            continue
        pid = entry.get("id")
        by_note[str(entry["note"]).strip()][pid if pid in ids else "段号待核"] = None
    return [f"{joined(places)}　{text}" for text, places in by_note.items()]


def chapter(root, version, label, variants, all_marks, errors, notes, previous=None, losses=None):
    def read(path):
        data = path.read_bytes()
        return json.loads(data), hashlib.sha256(data).hexdigest()

    terms, sheet_hash = read(root / "inputs/terms.json")
    rows, target_hash = read(root / "versions" / version / "target.json")
    index = {r["id"]: r["ja"] for r in rows}
    if not rows or len(index) != len(rows):
        raise ValueError(f"{label} 译稿为空或段号重复")
    lines = [
        f"## {cell(label)}　{cell(root.name)}　{cell(version)}",
        "",
        f"本版共 {len(rows)} 个段落或单元格，原文按字面命中术语表 {len(terms)} 行。",
        "",
        "| 表行 | 中文 | 译名和读音 | 同段可见的表中译名 | 同段未见字面对应 |",
        "| ---: | --- | --- | --- | --- |",
    ]
    approved = defaultdict(list)
    for item in terms:
        number, zh, ids = item["row"], item["zh"], item["ids"]
        if not ids or not set(ids).issubset(index):
            raise ValueError(f"{label} 术语表第 {number} 行的段号与译稿不符")
        pairs = candidates(item)
        names, found, covered = [], [], set()
        for name, reading in pairs:
            approved[name].append((number, reading))
            names.append(f"{name}（{reading or '读音待核'}）")
            same = [pid for pid in ids if name in index[pid]]
            if same:
                found.append(f"{name}　{joined(same)}")
                covered.update(same)
                variants[zh][label].add(name)
        if not pairs:
            names.append("译名空缺")
        if not pairs or any(not sound for _, sound in pairs):
            notes.append(f"{label} 第{number}行“{zh}”　译名或读音空缺，或无法逐项配对。")
        if len(pairs) > 1:
            names.insert(0, "多项候选")
        missed = joined(pid for pid in ids if pid not in covered)
        lines.append(
            "| "
            + " | ".join(map(cell, (number, zh, " / ".join(names), "；".join(found) or "—", missed)))
            + " |"
        )
    # A selected Japanese form can be approved even if the Chinese did not
    # contain the glossary headword verbatim. Keep these out of source hits.
    unmatched = {m["base"] for r in rows for m in r.get("ruby", [])} - approved.keys()
    manifest = root / "inputs/manifest.json"
    glossary = root / "inputs/glossary.json"
    if unmatched and manifest.is_file():
        expected = json.loads(manifest.read_bytes()).get("artifacts", {}).get("glossary.json")
        if expected:
            full, digest = read(glossary)
            if digest != expected:
                raise ValueError(f"{label} glossary.json 与冻结摘要不符")
            lines.extend(["", "### 按日文整词补查的注音", "",
                          "仅核对实际注音的词形和读音，中文义项须结合原句判断。", ""])
            for item in full:
                for name, reading in candidates(item):
                    if name in unmatched:
                        approved[name].append((item["row"], reading))
                        lines.append("- " + cell(
                            f"术语表第{item['row']}行“{item['zh']}”　{name}（{reading or '读音待核'}）"
                        ))
            lines.extend(["", f"冻结术语全表 SHA-256　{digest}"])
    marks = annotations(rows, approved, label, errors, notes)
    lines.extend(
        [
            "",
            "### 首次注音与全文复现",
            "",
            "| 实际词形 | 表行 | 字面首现 | 首次注音 | 后续注音 | 全文出现位置及次数 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for name in dict.fromkeys([*marks, *approved]):
        places = hits(rows, name)
        if not places:
            continue
        annotated = [f"{pid}（{rt}）" for pid, rt in marks.get(name, [])]
        if annotated:
            all_marks[name].append(f"{label} {joined(annotated)}")
            if marks[name][0][0] != places[0][0] or len(annotated) > 1:
                notes.append(
                    f"{label} “{name}”　首现于 {places[0][0]}，标注于 {joined(annotated)}，请核对注音范围。"
                )
        numbers = joined(str(n) for n, _ in approved.get(name, []))
        fields = (
            name,
            numbers,
            places[0][0],
            annotated[0] if annotated else "未注",
            joined(annotated[1:]),
            locations(places),
        )
        lines.append("| " + " | ".join(map(cell, fields)) + " |")
    if titles := title_checks(rows, terms):
        lines.extend([
            "", "### 篇名、单元名与课名",
            "", "只查本篇术语命中表。局部命中不能证明整题已审定。重要专名缺依据时列为待核，普通题名按语境判断。",
            "", "| 段号 | 完整题名 | 依据 | 表行 | 整题候选 |",
            "| --- | --- | --- | --- | --- |",
        ])
        for t in titles:
            fields = t["id"], t["zh"], t["status"], joined(map(str, t["rows"])), joined(t["ja"])
            lines.append("| " + " | ".join(map(cell, fields)) + " |")
    if pending := draft_questions(root, rows):
        lines.extend(["", "### 主译提出的核名与待审线索", "",
                      "以下为首稿提示，按本版核实。相同名称合并处理并列出各处，不能据此推定已经审定或自动扣分。", "",
                      *("- " + cell(t) for t in pending)])
    lines.extend(["", f"译稿文件 SHA-256　{target_hash}", "", f"命中术语文件 SHA-256　{sheet_hash}", ""])
    if previous:
        prior, prior_hash = read(root / "versions" / previous / "target.json")
        changes = lost_terms(terms, prior, rows, f"{label} {previous} → {version}")
        (losses if losses is not None else notes).extend(changes)
        lines.extend([f"前版 {cell(previous)} 文件 SHA-256　{prior_hash}", ""])
        if hints := list(revision_notes(root, previous, version, prior, rows)):
            lines.extend([
                "### 旧措辞与跨段联查", "",
                "按已有评分引句查正文及本版建议。相似字串仅供联查，须回看原意和当时裁决。", "",
                *("- " + cell(msg) for msg in hints), "",
            ])
    return lines


def report(chapters, previous=None):
    variants = defaultdict(lambda: defaultdict(set))
    all_marks = defaultdict(list)
    errors, notes, detail, losses = [], [], [], []
    for i, (root, version) in enumerate(chapters, 1):
        label = f"第{i}章" if len(chapters) > 1 else "本篇"
        detail.extend(chapter(root, version, label, variants, all_marks, errors, notes, previous, losses))
    for zh, observed in variants.items():
        if len({frozenset(forms) for forms in observed.values()}) > 1:
            forms = "，".join(f"{label} {joined(sorted(words))}" for label, words in observed.items())
            notes.append(f"跨章译名变体“{zh}”　{forms}。请按语境核对义项。")
    for name, chapters_marked in all_marks.items():
        if len(chapters_marked) > 1:
            notes.append(f"跨章重复注音“{name}”　{joined(chapters_marked)}。请核对全书或分章首现约定。")
    lines = [
        "# 中日术语与注音复查",
        "",
        "按原文段号核对同段字面对应。普通词、复合词和同义表达须结合上下文判断，"
        "表中命中不代表必须采用，未见字面对应也不能据此判定漏译。",
        "",
        "首现统计含标题、目录和复合词内的相同字串。每段只标一个同形词时，以首次出现的位置为准。"
        "跨章变体只比较各章实际出现的表内候选。",
        "",
    ]
    if previous:
        lines.extend([
            f"## 优先复核 · 正文中出现次数减少的审定译名（{len(losses)} 项）",
            "",
            "同段正文按表行合计，重叠位置只算一次，译注不计入。请核实原义和用词，提示不直接扣分。",
            "",
        ])
        lines.extend("- " + cell(msg) for msg in losses)
        lines.append("")
    for title, messages in (("注音冲突", errors), ("请人工核对", notes)):
        lines.extend([f"## {title}（{len(messages)} 项）", ""])
        lines.extend("- " + cell(msg) for msg in messages)
        lines.append("")
    return "\n".join(lines + detail), len(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairs", nargs="+", metavar="ROOT_OR_VERSION")
    parser.add_argument("--previous", help="对照前版正文，提示译名减少，按已有评分引句联查旧措辞")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if len(args.pairs) % 2:
        parser.error("请按 ROOT vN 成对列出各章")
    chapters = [(Path(a), b) for a, b in zip(args.pairs[::2], args.pairs[1::2])]
    versions = [v for _, v in chapters]
    if args.previous is not None:
        versions.append(args.previous)
    if any(Path(v).name != v or v in ("", ".", "..") for v in versions):
        parser.error("版本号必须是版本目录名")
    try:
        body, errors = report(chapters, previous=args.previous)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as out:
            out.write(body)
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(f"已生成 {args.out}，发现 {errors} 项注音冲突")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
