"""Read/write native XMind packages, leaving every non-content member intact."""
import hashlib
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

LANG = {"fr": "法語", "ja": "日語", "en": "英語"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _name(element):
    return etree.QName(element).localname if isinstance(element.tag, str) else ""


def _content(z):
    names = z.namelist()
    if len(names) != len(set(names)):
        raise ValueError("XMind 有重複封裝項目")
    for name in ("content.json", "content.xml"):
        if name in names:
            return name
    raise ValueError("不支援的 XMind 內容格式")


class _Note(HTMLParser):
    """Locate just text spans. Keep all native markup, attributes and layout intact."""
    def __init__(self, raw):
        super().__init__()
        self.raw = raw
        self.spans = []
        self.lines = [0] + [i + 1 for i, c in enumerate(raw) if c == "\n"]
        self.feed(raw)
        self.close()

    def handle_data(self, data):
        if self.cdata_elem or not data.strip():
            return
        line, column = self.getpos()
        start = self.lines[line - 1] + column
        stop = self.raw.find("<", start)
        if stop == -1:
            stop = len(self.raw)
        if unescape(self.raw[start:stop]) != data:
            raise ValueError("無法無損解析 XMind HTML 備註，請人工核對")
        self.spans.append((start, stop, data))


class _Map:
    def __init__(self, z, targets=None):
        self.name = _content(z)
        self.rows = {}
        self.objects = []
        self.targets = targets
        self.flags = []
        raw = z.read(self.name)
        if self.name == "content.json":
            self.root = json.loads(raw)
            sheets = self.root if isinstance(self.root, list) else self.root.get("sheets")
            if not sheets:
                raise ValueError("沒有 XMind 畫布")
            if "content.xml" in z.namelist():
                self.flags.append("以 content.json 為準，另存的相容版 content.xml 保持原樣")
            self._json(sheets, "sheet", (), None)
        else:
            parser = etree.XMLParser(resolve_entities=False, no_network=True)
            self.root = etree.fromstring(raw, parser).getroottree()
            if self.root.docinfo.doctype:
                raise ValueError("不支援含 DTD 的 XMind")
            self._xml(self.root.getroot(), "map", (), None)
        if not self.rows:
            raise ValueError("未找到可翻譯圖文")
        if targets is not None and self.rows.keys() != targets.keys():
            raise ValueError("導圖翻譯項目與原文不一致")

    def _text(self, key, value, branch):
        if not isinstance(value, str) or not value.strip():
            return value
        if key in self.rows:
            raise ValueError("導圖文字定位重複")
        self.rows[key] = dict(id=key, text=value, context=" › ".join(branch))
        if self.targets is None:
            return value
        target = self.targets.get(key)
        if not isinstance(target, str) or not target.strip():
            raise ValueError(f"缺少導圖譯文 {key}")
        return target

    def _object(self, kind, key, identifier, branch, parent, title, attributes):
        branch = (*branch, title or str(identifier or kind))
        self.objects.append(dict(kind=kind, path=key, id=identifier, parent=parent,
                                 branch=branch, attributes=attributes))
        return branch, identifier or key

    def _runs(self, root, key, branch):
        for index, part in enumerate(root.iter()):
            if _name(part) not in ("", "script", "style") and part.text:
                part.text = self._text(f"{key}/{index}.text", part.text, branch)
            if part is not root and part.tail:
                part.tail = self._text(f"{key}/{index}.tail", part.tail, branch)

    def _notes(self, notes, key, branch):
        if isinstance(notes, str):
            return self._text(key, notes, branch)
        if not isinstance(notes, dict):
            self.flags.append(key)
            return notes
        for kind, item in notes.items():
            value = item.get("content") if isinstance(item, dict) else item
            label = f"{key}/{kind}"
            if not isinstance(value, str) or kind not in ("plain", "html", "realHTML"):
                self.flags.append(label)
                continue
            if kind in ("html", "realHTML") and value.strip():
                chunks = []
                position = 0
                for i, (start, stop, text) in enumerate(_Note(value).spans):
                    chunks.append(value[position:start])
                    target = self._text(f"{label}/{i}", text, branch)
                    chunks.append(escape(target, quote=False))
                    position = stop
                value = "".join(chunks) + value[position:]
            else:
                value = self._text(label, value, branch)
            if isinstance(item, dict):
                item["content"] = value
            else:
                notes[kind] = value
        return notes

    def _json(self, node, path, branch, parent):
        if isinstance(node, list):
            for i, child in enumerate(node):
                self._json(child, f"{path}[{i}]", branch, parent)
            return
        if not isinstance(node, dict):
            return
        identifier = node.get("id")
        kind = node.get("class", path.split("/")[-1].split("[")[0])
        key = f"{path}#{identifier}" if identifier else path
        title = node.get("title")
        if identifier or title is not None or "attributedTitle" in node:
            attrs = {k: v for k, v in node.items() if k in (
                "end1Id", "end2Id", "style", "structureClass", "controlPoints", "href",
                "range", "markers", "image", "position", "extensions")}
            if not isinstance(title, (str, type(None))):
                raise ValueError(f"需手動處理標題 {key}")
            branch, parent = self._object(kind, key, identifier, branch, parent, title, attrs)
        runs = node.get("attributedTitle")
        if runs:
            if not isinstance(runs, list) or not all(
                    isinstance(r, dict) and isinstance(r.get("text"), str) for r in runs):
                raise ValueError(f"需手動處理富文字 {key}")
            if title is not None and title != "".join(r["text"] for r in runs):
                raise ValueError(f"富文字與標題不符 {key}")
            for i, run in enumerate(runs):
                run["text"] = self._text(f"{key}/title[{i}]", run["text"], branch)
            if title is not None:
                node["title"] = "".join(r["text"] for r in runs)
        elif title is not None:
            node["title"] = self._text(key + "/title", title, branch)
        if "notes" in node:
            node["notes"] = self._notes(node["notes"], key + "/notes", branch)
        for i, label in enumerate(node.get("labels") or []):
            if isinstance(label, str):
                node["labels"][i] = self._text(f"{key}/labels[{i}]", label, branch)
            elif isinstance(label, dict) and "text" in label:
                label["text"] = self._text(f"{key}/labels[{i}]", label["text"], branch)
            else:
                self.flags.append(f"{key}/labels[{i}]")
        for name in ("rootTopic", "relationships", "boundaries", "summaries", "topics"):
            if name in node:
                self._json(node[name], f"{key}/{name}", branch, parent)
        children = node.get("children")
        if isinstance(children, dict):
            for name, items in children.items():
                self._json(items, f"{key}/children/{name}", branch, parent)
        elif children is not None:
            self._json(children, f"{key}/children", branch, parent)
        if "extensions" in node:
            self.flags.append(key + "/extensions")

    def _xml(self, node, path, branch, parent):
        kind = _name(node)
        identifier = node.get("id")
        key = f"{path}#{identifier}" if identifier else path
        if kind in ("title", "label", "notes"):
            self._runs(node, key, branch)
            return
        if kind == "extensions":
            self.flags.append(key)
            return
        if kind in ("topic", "sheet", "relationship", "boundary", "summary"):
            title = next(("".join(x.itertext()) for x in node if _name(x) == "title"), "")
            branch, parent = self._object(kind, key, identifier, branch, parent, title, dict(node.attrib))
        for i, child in enumerate(node):
            if _name(child):
                self._xml(child, f"{key}/{_name(child)}[{i}]", branch, parent)

    def serialize(self):
        if self.name == "content.json":
            return json.dumps(self.root, ensure_ascii=False, separators=(",", ":")).encode()
        return etree.tostring(self.root, encoding="UTF-8", xml_declaration=True)


def extract(source: Path) -> list[dict]:
    with ZipFile(source) as z:
        return list(_Map(z).rows.values())


def render(source: Path, translations: dict[str, str], out: Path, lang: str) -> list[Path]:
    target = out / (LANG[lang] + "版.xmind")
    inventory = out / "導圖清單.json"
    review = out / "節點對照.html"
    with ZipFile(source) as original:
        before = _Map(original)
        translated = _Map(original, translations)
        resources = {}
        with ZipFile(target, "x") as output:
            output.comment = original.comment
            for member in original.infolist():
                if member.filename == before.name:
                    data = translated.serialize()
                else:
                    data = original.read(member)
                    resources[member.filename] = _sha(data)
                output.writestr(member, data)
        with ZipFile(target) as result:
            actual = _Map(result)
            if {k: v["text"] for k, v in actual.rows.items()} != translations:
                raise ValueError("導圖譯文回讀不符")
            # Invert text edits and compare the entire tree, including styles and endpoints.
            restored = _Map(result, {k: v["text"] for k, v in before.rows.items()})
            if restored.serialize() != before.serialize():
                raise ValueError("導圖結構或樣式改變")
            if result.namelist() != original.namelist() or any(
                    _sha(result.read(k)) != digest for k, digest in resources.items()):
                raise ValueError("導圖資源改變")
    report = dict(content=before.name, source_sha256=_sha(source.read_bytes()),
                  target_sha256=_sha(target.read_bytes()), objects=before.objects,
                  preserved_members=resources, text_count=len(before.rows),
                  structure_and_text="PASS", native_visual="NOT_COMPLETED",
                  manual_review=before.flags)
    inventory.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = [
        '<!doctype html><meta charset="utf-8"><title>節點對照</title>',
        '<style>table{border-collapse:collapse}td,th{border:1px solid #999;padding:.5em;'
        'white-space:pre-wrap;overflow-wrap:anywhere;vertical-align:top}</style>',
        f'<table><tr><th>編號及路徑</th><th>中文</th><th>{LANG[lang]}</th></tr>',
    ]
    for i, (key, item) in enumerate(before.rows.items(), 1):
        rows.append(f'<tr><td>{i}. {escape(item["context"])}<br>{escape(key)}</td>'
                    f'<td>{escape(item["text"])}</td><td>{escape(translations[key])}</td></tr>')
    review.write_text("".join(rows) + "</table>", encoding="utf-8")
    return [target, review, inventory]
