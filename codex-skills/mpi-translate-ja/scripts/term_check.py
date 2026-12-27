#!/usr/bin/env python3
"""Offline spelling and ruby concordance for one or more Japanese chapters."""

import argparse
import hashlib
import html
import json
import re
from collections import defaultdict
from pathlib import Path


def cell(value):
    return html.escape(str(value), quote=False).replace("|", r"\|").replace("\n", " / ")


def joined(items):
    return "、".join(items) or "—"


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


def chapter(root, version, label, variants, all_marks, errors, notes):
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
    lines.extend(["", f"译稿文件 SHA-256　{target_hash}", "", f"命中术语文件 SHA-256　{sheet_hash}", ""])
    return lines


def report(chapters):
    variants = defaultdict(lambda: defaultdict(set))
    all_marks = defaultdict(list)
    errors, notes, detail = [], [], []
    for i, (root, version) in enumerate(chapters, 1):
        label = f"第{i}章" if len(chapters) > 1 else "本篇"
        detail.extend(chapter(root, version, label, variants, all_marks, errors, notes))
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
    for title, messages in (("注音冲突", errors), ("请人工核对", notes)):
        lines.extend([f"## {title}（{len(messages)} 项）", ""])
        lines.extend("- " + cell(msg) for msg in messages)
        lines.append("")
    return "\n".join(lines + detail), len(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairs", nargs="+", metavar="ROOT_OR_VERSION")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if len(args.pairs) % 2:
        parser.error("请按 ROOT vN 成对列出各章")
    chapters = [(Path(a), b) for a, b in zip(args.pairs[::2], args.pairs[1::2])]
    if any(Path(v).name != v or v in (".", "..") for _, v in chapters):
        parser.error("版本号必须是版本目录名")
    try:
        body, errors = report(chapters)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as out:
            out.write(body)
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(f"已生成 {args.out}，发现 {errors} 项注音冲突")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
