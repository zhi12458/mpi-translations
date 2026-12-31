"""Editable French and Japanese lesson handouts, using the source DOCX layout."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import re
import unicodedata
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
STORY = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")
RUBY = re.compile(r"｜([^｜《》]+)《([^｜《》]+)》")
LABELS = {"fr": ("法文版", "中法對照版"), "ja": ("日文版", "中日對照版")}


def _stories(source):
    with ZipFile(source) as z:
        names = z.namelist()
        if "word/document.xml" not in names or len(set(names)) != len(names):
            raise ValueError("無效的 DOCX 或重複的封裝項目")
        for name in sorted(filter(STORY.fullmatch, names)):
            root = ET.fromstring(z.read(name), ET.XMLParser(resolve_entities=False, no_network=True))
            if any(node.tag in {W + k for k in ("del", "ins", "moveFrom", "moveTo",
                                                 "altChunk", "ruby", "dataBinding")}
                   for node in root.iter()):
                raise ValueError("請先在副本處理修訂、既有注音、資料綁定或嵌入的外部文件")
            yield name, root


def _segments(root):
    """Group fragmented Word runs, keeping field codes, links and line boundaries intact."""
    depth = 0
    previous = None
    groups = []
    for node in root.iter():
        if node.tag == W + "fldChar":
            kind = node.get(W + "fldCharType")
            depth += (kind == "begin") - (kind == "end")
            previous = None
        elif node.tag == W + "t" and not depth:
            if next(node.iterancestors(W + "fldSimple"), None) is not None:
                previous = None
                continue
            p = next(node.iterancestors(W + "p"))
            parent = node.getparent().getparent()
            if previous != (p, parent):
                groups.append((p, []))
                previous = p, parent
            groups[-1][1].append(node)
        elif node.tag in {W + t for t in ("br", "cr", "tab", "drawing", "pict",
                                         "footnoteReference", "endnoteReference", "sym")}:
            previous = None
    if depth:
        raise ValueError("Word 動態欄位不完整")
    for p, nodes in groups:
        text = "".join(n.text or "" for n in nodes)
        if text.strip():
            yield p, nodes, text


def _units(stories):
    i = 0
    for name, root in stories.items():
        paragraphs = {p: n for n, p in enumerate(root.iter(W + "p"), 1)}
        for p, nodes, text in _segments(root):
            i += 1
            style = p.find(f"{W}pPr/{W}pStyle")
            context = f"{name} p{paragraphs[p]}"
            if style is not None:
                context += " " + style.get(W + "val", "")
            cell = next(p.iterancestors(W + "tc"), None)
            if cell is not None:
                row = next(cell.iterancestors(W + "tr"))
                table = next(row.iterancestors(W + "tbl"))
                context += " r%d c%d" % (list(table.iterchildren(W + "tr")).index(row) + 1,
                                         list(row.iterchildren(W + "tc")).index(cell) + 1)
            yield {"id": f"H{i:04d}", "text": text, "context": context}, p, nodes


def extract(source: Path) -> list[dict]:
    units = [row for row, _, _ in _units(dict(_stories(source)))]
    if not units:
        raise ValueError("輔材中未找到可翻譯的 Word 文字")
    return units


def _separators(stories, units):
    """Repeat line and tab boundaries in the paired text, without repeating page breaks."""
    starts = {nodes[0] for _, _, nodes in units}
    gaps = {}
    for root in stories.values():
        pending = {}
        for node in root.iter():
            if node in starts:
                p = next(node.iterancestors(W + "p"))
                gaps[node] = pending.get(p, ["br"])
                pending[p] = []
            elif node.tag in (W + "br", W + "tab", W + "cr") and node.getparent().tag == W + "r":
                p = next(node.iterancestors(W + "p"), None)
                if p in pending:
                    pending[p].append("tab" if node.tag == W + "tab" else "br")
    return gaps


def _parts(text, lang):
    if lang != "ja":
        return [_text(text)]
    elements = []
    pos = 0
    for match in RUBY.finditer(text):
        if match.start() > pos:
            elements.append(_text(text[pos:match.start()]))
        ruby = ET.Element(W + "ruby")
        props = ET.SubElement(ruby, W + "rubyPr")
        for tag, value in (("rubyAlign", "center"), ("hps", "12"), ("hpsRaise", "24"),
                           ("hpsBaseText", "24"), ("lid", "ja-JP")):
            ET.SubElement(props, W + tag, {W + "val": value})
        for tag, value in (("rt", match[2]), ("rubyBase", match[1])):
            run = ET.SubElement(ET.SubElement(ruby, W + tag), W + "r")
            if tag == "rt":
                ET.SubElement(ET.SubElement(run, W + "rPr"), W + "sz", {W + "val": "12"})
            run.append(_text(value))
        elements.append(ruby)
        pos = match.end()
    if pos < len(text):
        elements.append(_text(text[pos:]))
    return elements


def _text(value):
    node = ET.Element(W + "t", {SPACE: "preserve"})
    node.text = value
    return node


def _checks(row, target, lang):
    source = row["text"]
    visible = RUBY.sub(r"\1", target) if lang == "ja" else target
    def digits(s):
        return Counter(re.findall(r"\d+", unicodedata.normalize("NFKC", s)))
    flags = []
    if digits(source) != digits(visible):
        flags.append("題號、數量或數字寫法有變")
    if len(re.findall("[？?]", source)) != len(re.findall("[？?]", visible)):
        flags.append("問句數有變")
    if re.search("[一-鿿]", source) and visible.strip() == source.strip():
        flags.append("與中文相同")
    if flags:
        return f"{row['id']} {'、'.join(flags)}"


def render(source: Path, translations: dict[str, str], out: Path, lang: str) -> list[Path]:
    titles = LABELS[lang]
    stories = dict(_stories(source))
    paired = deepcopy(stories)
    units = list(_units(stories))
    if not units or translations.keys() != {row["id"] for row, _, _ in units}:
        raise ValueError("輔材單元缺失、多餘或空白")
    checks = [
        "工作稿，需完成獨立審校和人工審定。以下為待核項目。",
        "□ 對照標題、問題對象、題號與子題層級、否定、程度、引文、法義及實踐口吻。",
        "□ 兩位獨立讀者只讀譯文，分別核對小組朗讀、問題易懂性及佛法理解。修訂後重新盲讀。",
        "□ 逐頁檢視字型、讀音、欄位、分頁、表格、圖片文字和手動換行。複查跨字型及強調範圍。",
        "□ 補入實際審閱意見和未決術語，未確認前請勿標示通過。",
    ]
    pair_units = list(_units(paired))
    separators = _separators(paired, pair_units)
    for (row, _, nodes), (_, p, pair_nodes) in zip(units, pair_units, strict=True):
        value = translations[row["id"]]
        if not isinstance(value, str) or not value.strip() or re.search(r"[\r\n\t]", value):
            raise ValueError(f"{row['id']} 需要單行非空譯文")
        issue = _checks(row, value, lang)
        if issue:
            checks.append(issue)
        parts = _parts(value, lang)
        if value != row["text"]:
            for part in parts:
                nodes[0].addprevious(part)
            for node in nodes:
                node.getparent().remove(node)
        # Keep the target within the same paragraph and cell. A new numbered
        # paragraph would change the numbering of all subsequent questions.
        run = ET.Element(W + "r")
        props = pair_nodes[0].getparent().find(W + "rPr")
        if props is not None:
            run.append(deepcopy(props))
        for separator in separators[pair_nodes[0]]:
            ET.SubElement(run, W + separator)
        run.extend(deepcopy(parts))
        link = next(pair_nodes[0].iterancestors(W + "hyperlink"), None)
        owner = p if link is None else ET.SubElement(p, W + "hyperlink", dict(link.attrib))
        owner.append(run)

    results = [out / (s + ".docx") for s in titles]
    with ZipFile(source) as original:
        for file, roots in zip(results, (stories, paired)):
            with ZipFile(file, "x") as result:
                for entry in original.infolist():
                    name = entry.filename
                    data = (ET.tostring(roots[name], encoding="UTF-8", xml_declaration=True)
                            if name in roots else original.read(entry))
                    result.writestr(deepcopy(entry), data)
            Document(file)
    checklist = out / "審閱清單.txt"
    with checklist.open("x", encoding="utf-8") as f:
        f.write("\n".join(checks) + "\n")
    return [*results, checklist]
