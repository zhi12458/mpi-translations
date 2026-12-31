"""Create and read back the two MPI Japanese Word editions from one approved text."""

from __future__ import annotations

import argparse
import sys
import hashlib
import json
import re
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

if sys.platform == "win32":
    MINCHO, GOTHIC, SONG, HEI = "Yu Mincho", "Yu Gothic", "SimSun", "Microsoft YaHei"
else:
    MINCHO, GOTHIC, SONG, HEI = "Hiragino Mincho ProN", "Hiragino Sans", "Songti SC", "PingFang SC"
INK, TEAL, MUTED = "202A2A", "1C514B", "526661"
STYLES = {
    "title": "Title",
    "subtitle": "Subtitle",
    "author": "Author",
    "body": "Normal",
    "quote": "Quotation",
    "source": "Reference",
    **{f"h{i}": f"Heading {i}" for i in range(1, 4)},
    **{f"toc{i}": f"Contents {i}" for i in range(1, 4)},
}
NAMES = {False: "日文阅读版.docx", True: "中日对照版.docx"}


def element(tag, **attrs):
    obj = OxmlElement("w:" + tag)
    for key, val in attrs.items():
        obj.set(qn("w:" + key), str(val))
    return obj


def digest(data):
    return hashlib.sha256(data).hexdigest()


def anchor(lang, key):
    # Word bookmark names are at most 40 characters and cannot contain spaces.
    code = key if re.fullmatch(r"[A-Za-z0-9_]{1,36}", key) else digest(key.encode())[:32]
    return f"{lang}_{code}"


def readings(row):
    """Resolve the first occurrence within a selected paragraph, rejecting ambiguous markup."""
    result = []
    for pair in row.get("ruby", []):
        base, rt = pair["base"], pair["reading"]
        pos = row["ja"].find(base)
        if pos < 0 or not base.strip() or not rt.strip() or any(c in base + rt for c in "\r\n\t"):
            raise ValueError(f"{row['id']}: unmatched or empty ruby {base!r}")
        result.append((pos, base, rt))
    result.sort()
    if any(a[0] + len(a[1]) > b[0] for a, b in zip(result, result[1:])):
        raise ValueError(f"{row['id']}: overlapping ruby")
    return result


def validate(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty JSON array")
    by_id = {r["id"]: r for r in rows}
    if len(by_id) != len(rows) or len({anchor("ja", k) for k in by_id}) != len(rows):
        raise ValueError("Duplicate paragraph ID or bookmark")
    for r in rows:
        role = r.get("role", "body")
        if (
            role not in STYLES
            or not r["id"].strip()
            or any(
                not isinstance(r[k], str) or "\r" in r[k] or (not r[k].strip() and not r.get("table"))
                for k in ("zh", "ja")
            )
        ):
            raise ValueError(f"{r['id']}: missing text, invalid role or CR")
        if role.startswith("toc"):
            target = by_id.get(r.get("target"))
            if (
                not target
                or target.get("role") != "h" + role[-1]
                or any(r[k].strip() != target[k].strip() for k in ("ja", "zh"))
            ):
                raise ValueError(f"{r['id']}: TOC title or level does not match its heading")
        readings(r)


def font(obj, family, size, color, lang="ja-JP", bold=False):
    # Explicit East Asian font and language keep Japanese glyph variants in mixed text.
    obj.font.name = family
    obj.font.size = Pt(size)
    obj.font.bold = bold
    obj.font.italic = False
    obj.font.color.rgb = RGBColor.from_string(color)
    rp = obj._element.get_or_add_rPr()
    fonts = rp.rFonts
    for attr in list(fonts.attrib):
        if "theme" in attr.lower():
            del fonts.attrib[attr]
    fonts.set(qn("w:eastAsia"), family)
    for attr in ("lang", "spacing", "kern"):
        for item in rp.findall(qn("w:" + attr)):
            rp.remove(item)
    rp.append(element("lang", val=lang, eastAsia=lang))


def styles(doc):
    def setup(
        name,
        family,
        size,
        leading,
        before=0,
        after=0,
        color=INK,
        bold=False,
        keep=False,
        lang="ja-JP",
        indent=0,
    ):
        style = (
            doc.styles[name]
            if name in doc.styles
            else doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        )
        if name != "Normal":
            style.base_style = doc.styles["Normal"]
        font(style, family, size, color, lang, bold)
        pp = style.element.get_or_add_pPr()
        for item in pp.xpath("./w:pBdr|./w:numPr|./w:contextualSpacing"):
            pp.remove(item)
        fmt = style.paragraph_format
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.first_line_indent = Pt(indent)
        fmt.line_spacing = Pt(leading)
        fmt.keep_with_next = fmt.keep_together = keep
        fmt.widow_control = True
        if name == "Normal":
            for name, value in [
                ("kinsoku", 1),
                ("overflowPunct", 0),
                ("autoSpaceDE", 0),
                ("autoSpaceDN", 0),
                ("snapToGrid", 0),
            ]:
                pp.insert_element_before(element(name, val=value), "w:spacing")

    setup("Normal", MINCHO, 10.5, 20.5, after=4, indent=10.5)
    setup("Title", MINCHO, 21, 37, 5, 5, TEAL, True, True)
    setup("Subtitle", MINCHO, 10, 19, color=MUTED, keep=True)
    setup("Author", MINCHO, 11, 21, 2, 14, bold=True, keep=True)
    for level, size in enumerate((14, 12, 11), 1):
        setup(f"Heading {level}", MINCHO, size, size * 2, 13, 4, TEAL, True, True)
        setup(f"Contents {level}", MINCHO, 10, 19, indent=(level - 1) * 15)
    setup("Quotation", MINCHO, 10.5, 20.5, 2, 5)
    setup("Reference", MINCHO, 9, 17, 2, 3, MUTED)
    setup("Original", SONG, 10.5, 18, 7, 6, MUTED, lang="zh-CN")
    setup("Japanese Cell", GOTHIC, 9, 17)
    setup("Chinese Cell", HEI, 9, 17, after=3, color=MUTED, lang="zh-CN")
    setup("Folio", GOTHIC, 8, 13, color=MUTED)
    label = doc.styles.add_style("Source ID", WD_STYLE_TYPE.CHARACTER)
    font(label, "Arial", 8, TEAL, bold=True)


def new_document(bilingual, status, title):
    doc = Document()
    styles(doc)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    # Leave just under forty 10.5 pt full-width glyphs on both sides of a translation pair.
    sec.left_margin = sec.right_margin = Mm(32)
    sec.top_margin, sec.bottom_margin = Mm(24), Mm(25)
    sec.footer_distance = Mm(14)
    doc.core_properties.title = title[:240]
    doc.core_properties.author = "MPI"
    doc.core_properties.comments = ""
    labels = {
        "work": ("作業稿　校閲未完了", "工作稿　审校未完成"),
        "reviewed": ("AI 校閲稿　監修前", "AI 审校稿　待人工审定"),
    }
    footer = sec.footer.paragraphs[0]
    footer.style = "Folio"
    footer.paragraph_format.tab_stops.add_tab_stop(
        sec.page_width - sec.left_margin - sec.right_margin, WD_TAB_ALIGNMENT.RIGHT
    )
    label = footer.add_run(("中日对照　" if bilingual else "日本語版　") + labels[status][bilingual])
    if bilingual:
        font(label, HEI, 8, MUTED, "zh-CN")
    footer.add_run().add_tab()
    footer._p.append(element("fldSimple", instr="PAGE"))
    return doc


def japanese(p, row):
    text = row["ja"]
    # Match on the whole paragraph: a ruby may split a note into several runs.
    notes = [m.span() for m in re.finditer(r"^（訳注）.*", text, re.MULTILINE)]

    def plain(start, end):
        for left, right in notes:
            if right <= start or left >= end:
                continue
            if start < left:
                p.add_run(text[start:left])
            stop = min(right, end)
            run = p.add_run(text[max(start, left):stop])
            run.font.color.rgb = RGBColor.from_string(MUTED)
            start = stop
        if start < end or not notes:
            p.add_run(text[start:end])

    cursor = 0
    if row.get("ruby"):
        # A fixed line box can put ruby against the preceding line in LibreOffice.
        # Use the same minimum baseline and allow the annotated line to expand.
        p.paragraph_format.line_spacing = p.style.paragraph_format.line_spacing
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    for pos, base, rt in readings(row):
        plain(cursor, pos)
        note = any(left <= pos < right for left, right in notes)
        color = MUTED if note else str(p.style.font.color.rgb)
        size = p.style.font.size.pt
        ruby = element("ruby")
        props = element("rubyPr")
        props.extend(
            [
                element("rubyAlign", val="center"),
                element("hps", val=round(size)),
                element("hpsRaise", val=round(size * 2)),
                element("hpsBaseText", val=round(size * 2)),
                element("lid", val="ja-JP"),
            ]
        )
        ruby.append(props)
        for tag, value, pts in (("rt", rt, round(size) / 2), ("rubyBase", base, size)):
            node = element(tag)
            run = p.add_run(value)
            font(run, p.style.font.name, pts, color, bold=p.style.font.bold)
            node.append(run._r)
            ruby.append(node)
        p.add_run()._r.append(ruby)
        cursor = pos + len(base)
    plain(cursor, len(text))


def add_number(doc, p, groups, key):
    if key not in groups:
        numbering = doc.part.numbering_part.element
        default = doc.styles["List Number"].element.pPr.numPr.numId.val
        abstract = numbering.num_having_numId(default).abstractNumId.val
        num = numbering.add_num(abstract)
        num.add_lvlOverride(ilvl=0).add_startOverride(1)
        groups[key] = num.numId
    prop = p._p.get_or_add_pPr().get_or_add_numPr()
    prop.get_or_add_ilvl().val = 0
    prop.get_or_add_numId().val = groups[key]
    p.paragraph_format.left_indent = Pt(19)
    p.paragraph_format.first_line_indent = Pt(-19)


def paragraph(p, r, lang, serial, bilingual):
    role = r.get("role", "body")
    source = lang == "zh"
    is_heading = role in ("title", "h1", "h2", "h3")
    if r.get("table"):
        p.style = "Chinese Cell" if source else "Japanese Cell"
    else:
        p.style = "Original" if source else STYLES[role]
    fmt = p.paragraph_format
    if source:
        p.add_run(r["id"] + "  ", "Source ID")
        # For long originals LibreOffice can move the entire Chinese paragraph
        # onto another page and leave its heading alone. At 10.5 pt this
        # template fits roughly 38 CJK characters per line, 38 lines per page.
        lines = sum(max(1, (len(s) + 37) // 38) for s in r["zh"].split("\n"))
        fmt.keep_with_next = is_heading or lines < 19
        if is_heading:
            fmt.space_before = Pt(14)
            fmt.space_after = Pt(0)
    elif bilingual:
        fmt.space_before = Pt(0)
    elif role == "title":
        fmt.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif role in ("subtitle", "author"):
        fmt.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if role == "quote":
        fmt.left_indent = fmt.right_indent = Pt(15)

    p._p.append(element("bookmarkStart", id=serial, name=anchor(lang, r["id"])))
    if source:
        p.add_run(r["zh"]).bold = is_heading
    else:
        japanese(p, r)
    if role.startswith("toc"):
        link = element("hyperlink", anchor=anchor(lang, r["target"]))
        for node in p._p.xpath("./w:bookmarkStart/following-sibling::w:r"):
            link.append(node)
        p._p.append(link)
    p._p.append(element("bookmarkEnd", id=serial))


def make_document(rows, bilingual, status, *, bilingual_page_breaks=()):
    title = next((r["ja"] for r in rows if r.get("role") == "title"), "")
    doc = new_document(bilingual, status, title)
    numbers, seen_tables = {}, set()
    serial = 0
    for name, records in groupby(rows, key=lambda r: r.get("table")):
        block = list(records)
        table = None
        if name:
            ncols = max(r["col"] for r in block) + 1
            nrows = max(r["row"] for r in block) + 1
            if (
                name in seen_tables
                or ncols * nrows != len(block)
                or any(divmod(i, ncols) != (r["row"], r["col"]) for i, r in enumerate(block))
            ):
                raise ValueError(f"{name}: expected a contiguous rectangular table in row-major order")
            seen_tables.add(name)
            table = doc.add_table(rows=nrows, cols=ncols)
            table.style = "Light Shading Accent 1"
            table.rows[0]._tr.get_or_add_trPr().append(element("tblHeader"))
        for r in block:
            cell = table.cell(r["row"], r["col"]) if table is not None else None
            for i, lang in enumerate(("zh", "ja") if bilingual else ("ja",)):
                if cell is None:
                    p = doc.add_paragraph()
                else:
                    p = cell.add_paragraph() if i else cell.paragraphs[0]
                serial += 1
                paragraph(p, r, lang, serial, bilingual)
                if lang == "zh" and r["id"] in bilingual_page_breaks:
                    p.paragraph_format.page_break_before = True
                # In the comparison edition the number belongs to the pair.
                # Alternating two counters causes some readers to count every line.
                if r.get("autonum"):
                    if i == 0:
                        add_number(doc, p, numbers, r["autonum"])
                    else:
                        p.paragraph_format.left_indent = Pt(19)
                        p.paragraph_format.first_line_indent = Pt(0)
    return doc


def read_text(node):
    """Word's Paragraph.text omits rubyBase. Exclude phonetics and the source ID."""
    pieces, ruby, position = [], [], 0
    for item in node.xpath(
        ".//w:t[not(ancestor::w:rt) and not(../w:rPr/w:rStyle[@w:val='SourceID'])]|.//w:br|.//w:tab"
    ):
        if item.tag == qn("w:t"):
            text = item.text or ""
            parent = item.getparent().getparent()
            if parent.tag == qn("w:rubyBase"):
                rt = parent.getparent().findtext(f"{qn('w:rt')}/{qn('w:r')}/{qn('w:t')}")
                ruby.append((position, text, rt))
        else:
            text = "\n" if item.tag == qn("w:br") else "\t"
        pieces.append(text)
        position += len(text)
    return "".join(pieces), ruby


def verify(path, rows, bilingual):
    doc = Document(path)
    paragraphs = doc.element.body.xpath(".//w:p")
    expected = [(r, lang) for r in rows for lang in (("zh", "ja") if bilingual else ("ja",))]
    if len(paragraphs) != len(expected):
        raise ValueError(f"{path}: paragraph count changed")
    for p, (r, lang) in zip(paragraphs, expected):
        names = p.xpath("./w:bookmarkStart/@w:name")
        links = p.xpath("./w:hyperlink/@w:anchor")
        label = p.xpath("./w:r[w:rPr/w:rStyle[@w:val='SourceID']]/w:t/text()")
        text, ruby = read_text(p)
        if (
            names != [anchor(lang, r["id"])]
            or text != r[lang]
            or ruby != (readings(r) if lang == "ja" else [])
            or links != ([anchor(lang, r["target"])] if r.get("target") else [])
            or label != ([r["id"] + "  "] if lang == "zh" else [])
        ):
            raise ValueError(
                f"{path.name}: failed Word text, ID, link or ruby check at {r['id']} ({lang})"
            )
    return {
        "sha256": digest(path.read_bytes()),
        "paragraphs": len(paragraphs),
        "ruby": len(doc.element.body.xpath(".//w:ruby")),
        "tables": len(doc.tables),
        "toc_links": len(doc.element.body.xpath(".//w:hyperlink[@w:anchor]")),
    }


def export(rows, dest, status="work", *, bilingual_page_breaks=()):
    validate(rows)
    page_breaks = set(bilingual_page_breaks)
    invalid = page_breaks - {r["id"] for r in rows if not r.get("table")}
    if invalid:
        raise ValueError(f"Unknown paragraph or table cell for page break: {sorted(invalid)}")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    report = {
        "status": status,
        "source_ids": [r["id"] for r in rows],
        "ja_text_sha256": digest(json.dumps([r["ja"] for r in rows], ensure_ascii=False).encode()),
        "documents": {},
    }
    if page_breaks:
        report["bilingual_page_breaks"] = [r["id"] for r in rows if r["id"] in page_breaks]
    # Publish only after both documents have been read back against the same text.
    with TemporaryDirectory(dir=dest) as d:
        for bilingual, name in NAMES.items():
            path = Path(d) / name
            make_document(rows, bilingual, status, bilingual_page_breaks=page_breaks).save(path)
            report["documents"][name] = verify(path, rows, bilingual)
        check = Path(d) / "word-check.json"
        check.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for name in [*NAMES.values(), check.name]:
            (Path(d) / name).replace(dest / name)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("dest", type=Path)
    cli.add_argument("--bilingual-page-break", action="append", default=[], metavar="SOURCE_ID")
    args = cli.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    # Only finish.py has the evidence needed to mark a reviewed edition.
    report = export(data, args.dest, "work", bilingual_page_breaks=args.bilingual_page_break)
    print(json.dumps(report["documents"], ensure_ascii=False))
