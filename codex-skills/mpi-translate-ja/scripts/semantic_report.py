#!/usr/bin/env python3
"""Publish a local, printable account of an already reviewed Chinese segmentation."""

import argparse
import sys
import hashlib
import io
import json
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

DECISIONS = {
    "approved": "原拆分通过复核",
    "revised_approved": "按复核意见调整了分界",
    "human_approved": "拆分经人工确认",
}
ROLES = {
    "title": "篇名",
    "subtitle": "副题",
    "author": "署名",
    "h1": "一级标题",
    "h2": "二级标题",
    "h3": "三级标题",
    "quote": "引文",
    "source": "出处",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def analysis_rows(root):
    for folder in sorted((root / "calls").glob("deepseek-*-analysis"), reverse=True):
        receipt_path = folder / "receipt.json"
        receipt = json.loads(receipt_path.read_bytes()) if receipt_path.exists() else None
        if receipt and receipt["status"] != "complete":
            continue
        data = (folder / "output.json").read_bytes()
        if receipt and receipt.get("output_sha256") != sha(data):
            raise ValueError("中文分析结果与调用记录不符")
        return json.loads(data)["rows"]
    raise ValueError("缺少已完成的中文分析")


def read_report(root):
    """Cross-check the files being joined. The workflow runs its full validator separately."""
    base = root / "semantic"
    original = (base / "source.dj").read_bytes()
    digest = sha(original)
    text_lines = [(n, s) for n, s in enumerate(original.decode().splitlines(), 1) if s.strip()]
    inputs = json.loads((root / "inputs/source.json").read_bytes())
    source = [s for s in inputs if s["zh"].strip()]
    analysis = analysis_rows(root)
    overview = json.loads((root / "work/approved.json").read_bytes())
    segments = jsonl(base / "chinese-semantic-segmentation.jsonl")
    reviews = jsonl(base / "chinese-semantic-segmentation-review.jsonl")
    ids = [r["id"] for r in source]
    if (
        not ids
        or len(set(ids)) != len(ids)
        or len(ids) != len(text_lines)
        or ids != [r["id"] for r in analysis]
        or ids != [r["id"] for r in overview]
        or ids != [r["origin"] for r in segments]
    ):
        raise ValueError("原文、语义分析、拆分或对应说明的段号及顺序不一致")
    changed = [s["paragraph_id"] for s in segments if s["changes"]]
    if [r["paragraph_id"] for r in reviews] != changed:
        raise ValueError("拆分复核记录缺失、重复或顺序不一致")
    by_id = {r["paragraph_id"]: r for r in reviews}
    entries = []
    for src, (n, zh), a, s, view in zip(source, text_lines, analysis, segments, overview):
        pid, lid = src["id"], f"L{n:03d}"
        split = s["segmented_chinese"]
        units = s["meaning_units"]
        if not (
            s["source_sha256"] == digest
            and s["source_line_sha256"] == sha(zh.encode())
            and s["source_line"] == n
            and s["paragraph_id"] == lid
            and zh == s["source_text"] == src["zh"] == view["zh"]
            and split == view["split"]
            and split.replace("｜", "") == zh
            and "".join(u["text"] for u in units) == zh
        ):
            raise ValueError(f"{pid} 原文或拆分版本不一致")
        if (
            s["status"] not in ("safe", "structural")
            or not a["meaning"].strip()
            or a["protect"] not in s["protected_constraints"]
            or not isinstance(view["english"], list)
        ):
            raise ValueError(f"{pid} 语义分析与本次复核不符")
        review = by_id.get(lid)
        if review:
            if (
                review["decision"] not in DECISIONS
                or review["resolved_status"] != "safe"
                or review["omission_count"]
                or review["addition_count"]
                or review["source_sha256"] != digest
                or not review["reason"].strip()
                or review["segmented_line_sha256"] != sha(split.encode())
            ):
                raise ValueError(f"{pid} 拆分复核未完成或已过期")
        elif split != zh:
            raise ValueError(f"{pid} 新拆分缺少复核")
        # A corrected boundary can differ from the original proposition grouping.
        # In that case the analysis describes the paragraph, not each revised unit.
        same_units = "｜".join(u["text"] for u in units) == split
        if not same_units and (not review or review["decision"] != "revised_approved"):
            raise ValueError(f"{pid} 语义单元与拆分界线不一致")
        entries.append((src, a, s, view, review, same_units))
    return digest, entries


def style_text(style, size, bold=False, color="000000"):
    style.font.name = "Times New Roman"
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor.from_string(color)
    fonts = style.element.get_or_add_rPr().rFonts
    for key in tuple(fonts.attrib):
        if "theme" in key.lower():
            del fonts.attrib[key]
    hei, song = ("Microsoft YaHei", "SimSun") if sys.platform == "win32" else ("PingFang SC", "Songti SC")
    fonts.set(qn("w:eastAsia"), hei if bold else song)
    fmt = style.paragraph_format
    # The bundled renderer otherwise rounds Chinese lines up to the Word grid.
    snap = OxmlElement("w:snapToGrid")
    snap.set(qn("w:val"), "0")
    style.element.get_or_add_pPr().append(snap)
    fmt.line_spacing = Pt(size + 5 if bold else size + 5.5)
    fmt.space_after = Pt(6 if bold else 4)
    fmt.space_before = Pt(12 if bold else 0)
    fmt.keep_with_next = bold
    fmt.keep_together = bold or size < 12
    fmt.widow_control = True


def new_report(title):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Inches(1)
    doc.core_properties.title = title
    doc.core_properties.author = "MPI 日语组翻译工具"
    style_text(doc.styles["Title"], 18, True)
    doc.styles["Title"].paragraph_format.space_before = Pt(0)
    for border in doc.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    style_text(doc.styles["Heading 1"], 15, True)
    style_text(doc.styles["Normal"], 12)
    style_text(doc.styles.add_style("Report Note", WD_STYLE_TYPE.PARAGRAPH), 11, color="404040")
    style_text(doc.styles["Footer"], 10)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    number = OxmlElement("w:fldSimple")
    number.set(qn("w:instr"), "PAGE")
    footer._p.append(number)
    doc.add_paragraph(title, "Title")
    return doc


def line(doc, label, value, secondary=False):
    p = doc.add_paragraph(style="Report Note" if secondary else "Normal")
    p.add_run(label + "　").bold = True
    p.add_run(value)
    return p


def build(root):
    source_hash, entries = read_report(root)
    article = next((e[0]["zh"] for e in entries if e[0]["role"] == "title"), "")
    title = (article + "　" if article else "") + "中文语义分析与拆分"
    doc = new_report(title)
    reviewed = sum(bool(e[4]) for e in entries)
    corrected = sum(bool(e[4]) and e[4]["decision"] == "revised_approved" for e in entries)
    count = sum(e[3]["split"].count("｜") + 1 for e in entries)
    review_note = f"其中 {corrected} 段按复核意见调整了分界。" if corrected else "均保留原分界。"
    doc.add_paragraph(
        f"原稿共 {len(entries)} 段，分为 {count} 个语义单元。"
        + (f"{reviewed} 段经独立复核，" + review_note if reviewed else "所有段落都保留原句。")
    )
    doc.add_paragraph(
        "按原稿段号查阅。「｜」标示语义分界。未列拆分的段落保留原句。"
        "本报告供人工审阅，复核结论仅涉及中文拆分，日译稿另行审定。"
    )
    has_english = any(view["english"] or view["en_note"] for _, _, _, view, _, _ in entries)
    if has_english:
        doc.add_paragraph(
            "E 代表英文原稿段号。“对应”后的数字区间指本段中文按标点划分的片段。"
            "中英文有差异时，以中文原稿为准。",
            "Report Note",
        )
    for src, analysis, record, view, review, same_units in entries:
        role = src["role"]
        label = ROLES.get(role, "目录" if role.startswith("toc") else "正文")
        if src.get("table"):
            label = f"表格第 {src['row'] + 1} 行第 {src['col'] + 1} 列"
        doc.add_heading(f"{src['id']}　{label}", 1)
        line(doc, "原文", src["zh"])
        if view["split"] != src["zh"]:
            line(doc, "语义拆分", view["split"])
        line(doc, "核心语义", analysis["meaning"])
        units = record["meaning_units"]
        for i, u in enumerate(units, 1):
            label = f"命题 {i}" if len(units) > 1 and same_units else "命题与指代"
            line(doc, label, f"{u['logic_relation']}　{u['semantic_roles']['proposition']}")
        line(doc, "需保留的含义", analysis["protect"])
        seen = {analysis["meaning"], analysis["protect"], ""}
        for risk in record["risk_items"]:
            # A short confirmation does not replace the interpretation it approved.
            for key, label in (("interpretation", "难点辨析"), ("constraint", "解释复核")):
                value = risk[key].strip()
                if value not in seen:
                    line(doc, label, value)
                    seen.add(value)
        if review:
            line(doc, "拆分复核", DECISIONS[review["decision"]] + "。" + review["reason"], True)
        if has_english:
            ref = "、".join(view["english"]) or "未对应到具体英文段落"
            if view["en_note"]:
                ref += "　" + view["en_note"]
            line(doc, "英文参考", ref, True)
    line(doc, "所选中文正文版本", "SHA-256　" + source_hash, True)
    return doc, len(entries), reviewed


def export(root, destination):
    doc, count, reviewed = build(root)
    buffer = io.BytesIO()
    doc.save(buffer)
    data = buffer.getvalue()
    reread = Document(io.BytesIO(data))
    if [p.text for p in reread.paragraphs] != [p.text for p in doc.paragraphs]:
        raise ValueError("导出后正文不一致")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as f:
        f.write(data)
    return {"paragraphs": count, "reviewed_splits": reviewed, "docx_sha256": sha(data)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    print(json.dumps(export(args.root, args.destination), ensure_ascii=False))
