"""Edit native slide text in place in a copy of a PPTX. Do not touch speaker notes."""
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
MANIFEST = "ppt/presentation.xml"
LABELS = {"en": "English", "fr": "Français", "ja": "日本語"}
FOOTER = 320040  # 0.35 in, EMU


def _xml(blob):
    return ET.fromstring(blob, parser=ET.XMLParser(resolve_entities=False, no_network=True))


def _bytes(node):
    return ET.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)


def _segments(para):
    """Keep fields, links, manual line breaks and changes of style separate."""
    group = []
    style = None
    for run in para:
        t = run.find(A + "t") if run.tag == A + "r" else None
        props = run.find(A + "rPr")
        key = ET.tostring(props, with_tail=False) if props is not None else None
        if group and (t is None or key != style):
            yield group
            group = []
        if t is not None:
            group.append(t)
            style = key
    if group:
        yield group


def _parts(root, number):
    tree = root.find(f"{P}cSld/{P}spTree")
    for i, para in enumerate(tree.iter(A + "p"), 1):
        obj = next((n for n in para.iterancestors()
                    if n.tag in (P + "sp", P + "graphicFrame", P + "cxnSp")), None)
        if obj is None:
            continue
        meta = obj.find(f"*/{P}cNvPr")
        for j, nodes in enumerate(_segments(para), 1):
            text = "".join(t.text or "" for t in nodes)
            if text.strip():
                key = f"s{number}.o{meta.get('id')}.p{i}.r{j}"
                yield {"id": key, "text": text,
                       "context": f"Slide {number} · {meta.get('name', '')} · paragraph {i}"}, nodes


def extract(source: Path) -> list[dict]:
    deck = Presentation(str(source))
    with ZipFile(source) as z:
        return [row for i, slide in enumerate(deck.slides, 1)
                for row, _ in _parts(_xml(z.read(str(slide.part.partname)[1:])), i)]


def _position(obj, shape, width):
    # Placeholders may inherit geometry from the layout or master.
    xfrm = obj.find(f"*/{A}xfrm")
    if xfrm is None:
        xfrm = obj.find(P + "xfrm")
    if xfrm is None and obj.find(P + "spPr") is not None:
        xfrm = ET.Element(A + "xfrm")
        obj.find(P + "spPr").insert(0, xfrm)
    if xfrm is None:
        raise ValueError("請先核對無法定位的簡報物件")
    off = xfrm.find(A + "off")
    if off is None:
        if shape.left is None or shape.top is None:
            raise ValueError("請先補齊母版位置")
        off = ET.Element(A + "off", x=str(shape.left), y=str(shape.top))
        xfrm.insert(0, off)
    off.set("x", str(int(off.get("x")) + width))
    if xfrm.find(A + "ext") is None:
        if shape.width is None or shape.height is None:
            raise ValueError("請先補齊母版尺寸")
        xfrm.insert(1, ET.Element(A + "ext", cx=str(shape.width), cy=str(shape.height)))


def _label(n, x, y, w, text):
    sp = ET.Element(P + "sp")
    nv = ET.SubElement(sp, P + "nvSpPr")
    ET.SubElement(nv, P + "cNvPr", id=str(n), name="MPI " + text)
    ET.SubElement(nv, P + "cNvSpPr", txBox="1")
    ET.SubElement(nv, P + "nvPr")
    pr = ET.SubElement(sp, P + "spPr")
    xf = ET.SubElement(pr, A + "xfrm")
    ET.SubElement(xf, A + "off", x=str(x), y=str(y))
    ET.SubElement(xf, A + "ext", cx=str(w), cy=str(FOOTER))
    ET.SubElement(ET.SubElement(pr, A + "prstGeom", prst="rect"), A + "avLst")
    ET.SubElement(ET.SubElement(pr, A + "solidFill"), A + "srgbClr", val="19354B")
    body = ET.SubElement(sp, P + "txBody")
    ET.SubElement(body, A + "bodyPr", anchor="ctr", tIns="0", bIns="0")
    para = ET.SubElement(body, A + "p")
    ET.SubElement(para, A + "pPr", algn="ctr")
    run = ET.SubElement(para, A + "r")
    style = ET.SubElement(run, A + "rPr", sz="1300", b="1")
    ET.SubElement(ET.SubElement(style, A + "solidFill"), A + "srgbClr", val="FFFFFF")
    ET.SubElement(run, A + "t").text = text
    return sp


def _pair(original, translated, slide, width, height, lang):
    # Review copy is static. Relationships remain local to this slide.
    for tag in (P + "timing", P + "transition"):
        for node in original.findall(tag):
            original.remove(node)
    tree = original.find(f"{P}cSld/{P}spTree")
    target = translated.find(f"{P}cSld/{P}spTree")
    shapes = {s.shape_id: s for s in slide.shapes}
    ids = [int(n.get("id")) for n in tree.iter(P + "cNvPr")]
    if len(ids) != len(set(ids)):
        raise ValueError("原稿物件 ID 重複")
    highest = max(ids, default=0)
    remap = {str(k): str(highest + i) for i, k in enumerate(ids, 1)}
    copies = []
    for node in target:
        if node.tag in (P + "nvGrpSpPr", P + "grpSpPr", P + "extLst"):
            continue
        obj = deepcopy(node)
        meta = obj.find(f"*/{P}cNvPr")
        if meta is None or int(meta.get("id")) not in shapes:
            raise ValueError("對照版含無法直接拼接的物件，請另行製作並核對")
        _position(obj, shapes[int(meta.get("id"))], width)
        for n in obj.iter(P + "cNvPr"):
            n.set("id", remap[n.get("id")])
        for n in obj.iter(A + "stCxn", A + "endCxn"):
            if n.get("id") in remap:
                n.set("id", remap[n.get("id")])
        for n in obj.iter("{http://schemas.microsoft.com/office/drawing/2014/main}creationId"):
            n.set("id", "{" + str(uuid4()).upper() + "}")
        copies.append(obj)
    last = highest + len(ids)
    copies.extend([_label(last + 1, 0, height, width, "中文"),
                   _label(last + 2, width, height, width, LABELS[lang])])
    ext = tree.find(P + "extLst")
    at = len(tree) if ext is None else tree.index(ext)
    tree[at:at] = copies
    return original


def render(source: Path, translations: dict[str, str], out: Path, lang: str) -> list[Path]:
    deck = Presentation(str(source))
    width, height = deck.slide_width, deck.slide_height
    if 2 * width > 51206400 or height + FOOTER > 51206400:
        raise ValueError("雙欄超過 PowerPoint 頁面尺寸上限，請先等比調整工作副本")
    single, paired = {}, {}
    expected = {}
    paired_text = []
    with ZipFile(source) as z:
        for i, slide in enumerate(deck.slides, 1):
            key = str(slide.part.partname)[1:]
            original = _xml(z.read(key))
            translated = deepcopy(original)
            for row, nodes in _parts(translated, i):
                value = translations.get(row["id"])
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("缺少譯文 " + row["id"])
                expected[row["id"]] = value
                if value != row["text"]:
                    nodes[0].text = value
                    for t in nodes[1:]:
                        t.text = ""
            paired_text.extend(row["text"] for row, _ in _parts(original, i))
            paired_text.extend(row["text"] for row, _ in _parts(translated, i))
            paired_text.extend(["中文", LABELS[lang]])
            single[key] = _bytes(translated)
            paired[key] = _bytes(_pair(original, translated, slide, width, height, lang))
        if set(expected) != set(translations):
            raise ValueError("簡報譯文物件與原文不符")
        manifest = _xml(z.read(MANIFEST))
        size = manifest.find(P + "sldSz")
        size.set("cx", str(2 * width))
        size.set("cy", str(height + FOOTER))
        size.set("type", "custom")
        paired[MANIFEST] = _bytes(manifest)
        outputs = [out / "target.pptx", out / "bilingual.pptx"]
        for file, edits in zip(outputs, (single, paired)):
            with ZipFile(file, "x") as result:
                for info in z.infolist():
                    name = info.filename
                    data = edits[name] if name in edits else z.read(info)
                    result.writestr(name, data, compress_type=info.compress_type)
            with ZipFile(file) as result:
                if result.testzip() or result.namelist() != z.namelist():
                    raise ValueError("簡報壓縮檔檢查失敗")
                for name in z.namelist():
                    if name not in edits and result.read(name) != z.read(name):
                        raise ValueError("附件、關係或備註有變動 " + name)
            if len(Presentation(str(file)).slides) != len(deck.slides):
                raise ValueError("簡報頁數不符")
    if {r["id"]: r["text"] for r in extract(outputs[0])} != expected:
        raise ValueError("譯文物件回讀不符")
    if [r["text"] for r in extract(outputs[1])] != paired_text:
        raise ValueError("雙欄對照物件回讀不符")
    return outputs
