"""Export and verify the three frozen Word working copies. No model or network access."""

from __future__ import annotations

import re
import sys
from io import BytesIO
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

EDITIONS = {
    "中法对照稿.docx": ("zh", "fr"),
    "独立回译稿.docx": ("back",),
    "法语清稿.docx": ("fr",),
}
STYLES = {
    "title": "Title", "heading": "Heading 1", "paragraph": "Normal", "toc": "Sommaire",
    "list": "List Paragraph", "quote": "Citation", "note": "Note", "table": "Cellule",
}
HAN = re.compile(r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")


def _validate(rows, target_hash):
    if not isinstance(target_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", target_hash):
        raise ValueError("缺少有效的法语版本 SHA-256")
    if not isinstance(rows, list) or not rows:
        raise ValueError("缺少 Word 显示块")
    seen = set()
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or any(
            not isinstance(row.get(k), str) or not row[k].strip() or "\r" in row[k]
            for k in ("id", "kind", "zh", "fr", "back")
        ):
            raise ValueError(f"第 {i} 块缺少文字、编号、类型或含有回车符")
        if row["id"] in seen or row["kind"] not in STYLES:
            raise ValueError(f"{row['id']} 编号重复或类型错误")
        if HAN.search(row["fr"]):
            raise ValueError(f"{row['id']} 法语稿含汉字")
        seen.add(row["id"])


def _style(doc, name, size=12, *, bold=False, color="111111", before=0, indent=0):
    styles = doc.styles
    style = styles[name] if name in styles else styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    if name != "Normal":
        style.base_style = styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor.from_string(color)
    style.font.bold = bold
    fonts = style.element.rPr.rFonts
    for key in list(fonts.attrib):
        if "theme" in key.lower():
            del fonts.attrib[key]
    fonts.set(qn("w:eastAsia"), "SimSun" if sys.platform == "win32" else "Songti SC")
    fmt = style.paragraph_format
    fmt.line_spacing, fmt.space_before, fmt.space_after = 1.1, Pt(before), Pt(6)
    fmt.left_indent = Pt(indent)
    fmt.widow_control = True
    for border in style.element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")


def _setup(doc, name, target_hash, sample):
    clean = EDITIONS[name] == ("fr",)
    if clean:
        label = "Exemple fictif" if sample else "Version de travail"
        title = "Texte français"
    else:
        label = "模拟样例" if sample else "工作稿"
        title = Path(name).stem
    props = doc.core_properties
    props.title, props.subject, props.identifier = title, label, target_hash
    props.author, props.comments = "", ""
    props.language = "fr-FR" if clean else "zh-CN"
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Inches(1)
    _style(doc, "Normal")
    _style(doc, "Title", 18, bold=True, color="000000")
    _style(doc, "Heading 1", 15, bold=True, color="000000", before=12)
    _style(doc, "Sommaire", indent=12)
    _style(doc, "List Paragraph", indent=16)
    _style(doc, "Citation", indent=20)
    _style(doc, "Cellule", indent=12)
    _style(doc, "Note", 11, color="444444")
    _style(doc, "Repère", 10, bold=True, color="26625F", before=4)
    _style(doc, "Header", 11, bold=True, color="265552")
    _style(doc, "Footer", 10, color="555555")
    head = section.header.paragraphs[0]
    head.text = f"{title}    {label}"
    foot = section.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    foot._p.append(field)


def _build(name, rows, target_hash, sample):
    doc = Document()
    _setup(doc, name, target_hash, sample)
    fields = EDITIONS[name]
    for row in rows:
        if fields != ("fr",):
            marker = doc.add_paragraph(row["id"], "Repère")
            marker.paragraph_format.keep_with_next = True
            marker.paragraph_format.space_after = Pt(2)
        for key in fields:
            p = doc.add_paragraph(style=STYLES[row["kind"]])
            lang = OxmlElement("w:lang")
            lang.set(qn("w:val"), "fr-FR" if key == "fr" else "zh-CN")
            text = row[key]
            p.add_run(text)._r.get_or_add_rPr().append(lang)
            if "\n" in text:
                # Estimate wrapping in the 6.5-inch column without pinning long passages.
                width = 72 if key == "fr" else 36
                lines = sum(max(1, ceil(len(line) / width)) for line in text.split("\n"))
                if lines <= 8:
                    p.paragraph_format.keep_together = True
            if key == "zh" or row["kind"] in ("title", "heading"):
                p.paragraph_format.keep_with_next = True
            if key == "zh":
                p.paragraph_format.space_after = Pt(3)
            if fields != ("fr",):
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(2 if key == "zh" else 4)
    data = BytesIO()
    doc.save(data)
    return data.getvalue()


def _check(path, rows, expected):
    # Compare all package parts, ignoring ZIP timestamps and compression. This also
    # catches edits outside paragraph.text, e.g. tracked runs, comments or extra headers.
    with ZipFile(path) as actual, ZipFile(BytesIO(expected)) as reference:
        if sorted(actual.namelist()) != sorted(reference.namelist()):
            raise ValueError(f"{path.name} 的文档部件已变化，请检查批注、附件或缺失部件")
        for part in reference.namelist():
            if actual.read(part) != reference.read(part):
                raise ValueError(f"{path.name} 版本或内容不符，差异位于 {part}")
    fields = EDITIONS[path.name]
    keys = fields if fields == ("fr",) else ("id", *fields)
    paragraphs = [p.text for p in Document(path).paragraphs]
    if paragraphs != [row[k] for row in rows for k in keys]:
        raise ValueError(f"{path.name} 回读内容或顺序不符")


def export_docs(folder: Path, rows: list[dict], target_hash: str, *, sample: bool = False) -> None:
    """Stage and read back all three files before placing them in a fresh destination."""
    _validate(rows, target_hash)
    try:
        folder.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=folder) as tmp:
            for name in EDITIONS:
                if (folder / name).exists():
                    raise ValueError(f"{name} 已存在，请使用新的版本目录")
                data = _build(name, rows, target_hash, sample)
                path = Path(tmp) / name
                path.write_bytes(data)
                _check(path, rows, data)
            for name in EDITIONS:
                (Path(tmp) / name).replace(folder / name)
    except (OSError, BadZipFile) as exc:
        raise ValueError(f"Word 导出失败，{exc}") from exc


def verify_docs(folder: Path, rows: list[dict], target_hash: str, *, sample: bool = False) -> None:
    """Verify unedited working copies against the caller's source-bound rows and target hash."""
    _validate(rows, target_hash)
    for name in EDITIONS:
        try:
            _check(folder / name, rows, _build(name, rows, target_hash, sample))
        except (OSError, BadZipFile) as exc:
            raise ValueError(f"{name} 无法打开，{exc}") from exc
