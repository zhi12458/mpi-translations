#!/usr/bin/env python3
"""Prepare local, source-bound Chinese inputs for MPI Japanese translation."""

import argparse
import hashlib
import io
import json
import posixpath
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
ROLES = {"title", "subtitle", "author", "h1", "h2", "h3", "body", "quote", "source"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def selection(spec):
    if spec is None:
        return None
    result = set()
    for part in spec.split(","):
        match = re.fullmatch(r"P?(\d+)(?:-P?(\d+))?", part.strip())
        if not match:
            raise ValueError(f"选段格式错误：{part}")
        start = int(match[1])
        end = int(match[2] or start)
        if not 1 <= start <= end <= 1_000_000:
            raise ValueError(f"选段范围错误：{part}")
        result.update(range(start, end + 1))
    return result


def role_map(spec):
    result = {}
    for pair in spec.split(",") if spec else ():
        key, _, role = pair.partition("=")
        if role not in ROLES:
            raise ValueError(f"未知段落角色：{pair}")
        for i in selection(key):
            if i in result:
                raise ValueError(f"重复指定角色：P{i:03d}")
            result[i] = role
    return result


def paragraph(p):
    """Keep the literal w:t stream. Preserve inline breaks separately by offset."""
    parts, controls = [], []
    offset = 0
    for node in p.iter():
        if node.tag == W + "t":
            part = node.text or ""
            parts.append(part)
            offset += len(part)
        elif node.tag in (W + "br", W + "cr", W + "tab") and W + "val" not in node.attrib:
            controls.append({"at": offset, "kind": node.get(W + "type", node.tag[len(W) :])})
    return "".join(parts), controls


def word_body(data):
    with ZipFile(io.BytesIO(data)) as z:
        body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    if body is None:
        raise ValueError("未找到 Word 正文")
    for name in (
        "ins",
        "del",
        "moveFrom",
        "moveTo",
        "txbxContent",
        "ruby",
        "footnoteReference",
        "endnoteReference",
        "sdt",
    ):
        if body.find(".//" + W + name) is not None:
            raise ValueError(f"Word 包含须人工核定的内容：{name}")
    if body.find(".//" + W + "tc/" + W + "tbl") is not None:
        raise ValueError("嵌套表格须另行核定")
    return body


def word_value(el, path, default=""):
    child = el.find("/".join(W + name for name in path.split("/")))
    return child.get(W + "val", default) if child is not None else default


def cells(table):
    for rn, tr in enumerate(table.findall(W + "tr"), 1):
        for cn, tc in enumerate(tr.findall(W + "tc"), 1):
            yield rn, cn, tc


def handbook(data):
    records = []
    pi = ti = 0
    for node in word_body(data):
        if node.tag == W + "p":
            pi += 1
            text, controls = paragraph(node)
            records.append({"paragraph": pi, "text": text, "controls": controls})
        elif node.tag == W + "tbl":
            ti += 1
            rows = []
            for rn, _, tc in cells(node):
                while len(rows) < rn:
                    rows.append([])
                rows[rn - 1].append("\n".join(paragraph(p)[0] for p in tc.findall(W + "p")))
            records.append({"table": ti, "rows": rows})
    return records


def table_source(ti, table):
    """Keep each cell intact, including paragraph boundaries and empty cells."""
    for rn, cn, tc in cells(table):
        uid = f"T{ti:03d}R{rn:03d}C{cn:03d}"
        text, controls, paragraphs = [], [], []
        offset = 0
        for p in tc.findall(W + "p"):
            part, markers = paragraph(p)
            if paragraphs:
                controls.append({"at": offset, "kind": "paragraph"})
            paragraphs.append(
                {
                    "start": offset,
                    "numId": word_value(p, "pPr/numPr/numId"),
                    "ilvl": word_value(p, "pPr/numPr/ilvl"),
                }
            )
            controls.extend({**c, "at": c["at"] + offset} for c in markers)
            text.append(part)
            offset += len(part)
        location = {"id": uid, "table": f"T{ti:03d}", "row": rn - 1, "col": cn - 1}
        info = {
            **location,
            "controls": controls,
            "paragraphs": paragraphs,
            "gridSpan": word_value(tc, "tcPr/gridSpan", "1"),
            "vMerge": word_value(tc, "tcPr/vMerge", "continue")
            if tc.find(W + "tcPr/" + W + "vMerge") is not None
            else None,
        }
        yield {**location, "zh": "".join(text), "role": "body"}, info


def bind_contents(source, structure):
    """Bind native linked TOC entries to selected headings, preserving page text as evidence."""
    bookmarks = {key: s["id"] for s in structure for key in s.get("bookmarks", [])}
    index = {p["id"]: p for p in source}
    for info in structure:
        toc = re.fullmatch(r"TOC\s*([123])", info.get("style", ""), re.I)
        if not toc or info["id"] not in index:
            continue
        row = index[info["id"]]
        targets = {bookmarks.get(key) for key in info["links"]}
        if len(targets) != 1 or not targets.issubset(index):
            raise ValueError(f"{row['id']} 目录未唯一指向所选标题，请检查链接及选段")
        target = index[targets.pop()]
        title = row["zh"]
        tabs = [c["at"] for c in info["controls"] if c["kind"] == "tab"]
        if tabs and title[: tabs[-1]] == target["zh"]:
            info["raw_text"] = title
            info["raw_controls"] = info["controls"]
            info["controls"] = [c for c in info["controls"] if c["at"] < tabs[-1]]
            title = title[: tabs[-1]]
        if title != target["zh"] or target["role"] != "h" + toc[1]:
            raise ValueError(f"{row['id']} 目录与正文标题或层级不符")
        row.update(zh=title, role="toc" + toc[1], target=target["id"])


def decimal_groups(data):
    """Only map directly supported single-level decimal counters to Word's autonum."""
    with ZipFile(io.BytesIO(data)) as z:
        if "word/numbering.xml" not in z.namelist():
            return set()
        numbering = ET.fromstring(z.read("word/numbering.xml"))
    definitions = set()
    for group in numbering.findall(W + "abstractNum"):
        levels = group.findall(W + "lvl")
        if (
            len(levels) == 1
            and word_value(levels[0], "numFmt") == "decimal"
            and word_value(levels[0], "start", "1") == "1"
            and word_value(levels[0], "lvlText") == "%1."
        ):
            definitions.add(group.get(W + "abstractNumId"))
    return {
        n.get(W + "numId")
        for n in numbering.findall(W + "num")
        if word_value(n, "abstractNumId") in definitions and n.find(W + "lvlOverride") is None
    }


def word_source(data, selected, roles, tables):
    source, structure = [], []
    pi = ti = 0
    decimal = decimal_groups(data)
    for node in word_body(data):
        if node.tag == W + "p":
            pi += 1
            if selected is not None and pi not in selected:
                continue
            uid = f"P{pi:03d}"
            text, controls = paragraph(node)
            style = word_value(node, "pPr/pStyle")
            heading = re.fullmatch(r"(?:Heading|标题)?\s*([123])", style, re.I)
            inferred = f"h{heading[1]}" if heading else "body"
            if style.lower() in ("title", "subtitle", "author", "quote"):
                inferred = style.lower()
            role = roles.get(pi, inferred)
            info = {
                "id": uid,
                "style": style,
                "controls": controls,
                "numId": word_value(node, "pPr/numPr/numId"),
                "ilvl": word_value(node, "pPr/numPr/ilvl"),
                "links": [
                    h.get(W + "anchor") for h in node.iter(W + "hyperlink") if h.get(W + "anchor")
                ],
                "bookmarks": [b.get(W + "name") for b in node.iter(W + "bookmarkStart")],
            }
            if not info["links"] and style.lower().startswith("toc"):
                fields = "".join(e.text or "" for e in node.iter(W + "instrText"))
                info["links"] = re.findall(r"(?i)\bPAGEREF\s+([^\s\\]+)", fields)
            structure.append(info)
            if text.strip():
                source.append({"id": uid, "zh": text, "role": role})
                if info["numId"] in decimal and info["ilvl"] in ("", "0"):
                    source[-1]["autonum"] = info["numId"]
        elif node.tag == W + "tbl":
            ti += 1
            if (tables is None and selected is not None) or (tables is not None and ti not in tables):
                continue
            for row, info in table_source(ti, node):
                source.append(row)
                structure.append(info)
    if tables and max(tables) > ti:
        raise ValueError("所选表格超出原稿范围")
    if selected and max(selected) > pi:
        raise ValueError("所选段落超出原稿范围")
    bind_contents(source, structure)
    dj = "\n\n".join(item["zh"] for item in source) + "\n"
    return source, structure, dj


def line_source(data, selected, roles, djot):
    source, structure, lines = [], [], []
    text = data.decode("utf-8-sig")
    original = text.splitlines(keepends=True)
    if selected and max(selected) > len(original):
        raise ValueError("所选行号超出原稿范围")
    for i, line in enumerate(original, 1):
        if selected is not None and i not in selected:
            continue
        lines.append(line)
        uid = f"P{i:03d}"
        raw = line.rstrip("\r\n")
        structure.append({"id": uid, "line": i})
        if not raw.strip():
            continue
        heading = re.match(r"^(#{1,3})\s+", raw) if djot else None
        role = roles.get(i, f"h{len(heading[1])}" if heading else "body")
        source.append({"id": uid, "zh": raw, "role": role})
    return source, structure, "".join(lines)


def glossary(data, sheet=None):
    """Read the approved three-column schema, preserving cell contents and row numbers."""

    def rich_text(el):
        return "".join(n.text or "" for n in el.findall("{*}t") + el.findall("{*}r/{*}t"))

    with ZipFile(io.BytesIO(data)) as z:
        sheets = ET.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")
        matches = [s for s in sheets if sheet is None or s.get("name") == sheet]
        if len(matches) != 1:
            raise ValueError("请指定唯一术语工作表 --sheet")
        meta = matches[0]
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next((r.get("Target") for r in rels if r.get("Id") == meta.get(R + "id")), None)
        if not target:
            raise ValueError("术语工作表缺失")
        path = posixpath.normpath(posixpath.join("xl", target)).lstrip("/")
        rows = ET.fromstring(z.read(path)).findall(".//{*}sheetData/{*}row")
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = [rich_text(s) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
    result = []
    for row in rows:
        rn = int(row.get("r"))
        fields = {}
        for c in row.findall("{*}c"):
            column = c.get("r").rstrip("0123456789")
            if column not in ("A", "B", "C"):
                continue
            if c.find("{*}f") is not None:
                raise ValueError(f"术语表包含公式，须先核实原值：{column}{rn}")
            value = c.findtext("{*}v", "")
            if c.get("t") == "s":
                value = shared[int(value)]
            elif c.get("t") == "inlineStr":
                value = rich_text(c.find("{*}is"))
            fields[column] = value
        zh, ja, reading = [fields.get(col, "") for col in "ABC"]
        if rn == 1:
            if (zh, ja, reading) != ("中文术语", "日语术语", "日语术语读音"):
                raise ValueError("术语表列名与预期不符")
        elif zh.strip() or ja.strip() or reading.strip():
            result.append({"row": rn, "zh": zh, "ja": ja, "reading": reading})
    if not result or rows[0].get("r") != "1":
        raise ValueError("术语表缺少有效标题或词条")
    return meta.get("name"), result


def matched_terms(items, source):
    matches = []
    for item in items:
        term = item["zh"].strip()
        ids = [p["id"] for p in source if term and term in p["zh"]]
        if ids:
            matches.append({**item, "ids": ids})
    return matches


def prepare(args):
    source_path = args.source
    selected, roles = selection(args.select), role_map(args.roles)
    data, rules, workbook = (p.read_bytes() for p in (source_path, args.rules, args.glossary))
    ext = source_path.suffix.lower()
    if ext == ".docx":
        source, structure, dj = word_source(data, selected, roles, selection(args.tables))
    elif ext in (".dj", ".djot", ".txt") and not args.tables:
        source, structure, dj = line_source(data, selected, roles, ext != ".txt")
    else:
        raise ValueError("支持 .docx、.txt、.dj、.djot，表格选择只适用于 Word")
    if not source or not {f"P{i:03d}" for i in roles}.issubset({p["id"] for p in source}):
        raise ValueError("选择为空，或角色指定到未选、空白的段落")
    sheet, items = glossary(workbook, args.sheet)
    terms = matched_terms(items, source)
    manifest = {
        "source": {
            "name": source_path.name,
            "sha256": sha(data),
            "select": args.select,
            "tables": args.tables,
            "roles": args.roles,
            "units": len(source),
        },
        "rules": {"name": args.rules.name, "sha256": sha(rules)},
        "glossary": {
            "name": args.glossary.name,
            "sha256": sha(workbook),
            "sheet": sheet,
            "rows": len(items),
            "matched_rows": len(terms),
        },
    }
    if args.english or args.english_sha256 or args.english_scope or args.english_select is not None:
        if not (args.english and args.english_sha256 and (args.english_scope or "").strip()):
            raise ValueError("英文参考须同时指定人工确认版本的文件、SHA-256 和范围")
        digest = sha(args.english.read_bytes())
        if digest != args.english_sha256.lower():
            raise ValueError("英文参考文件与人工确认版本不符")
        manifest["english"] = {
            "name": args.english.name,
            "sha256": digest,
            "scope": args.english_scope,
            "check": "hash_only",
        }
        if args.english_select is not None:
            selection(args.english_select)
            manifest["english"]["select"] = args.english_select
    files = {
        "source.json": encode(source),
        "source.dj": dj.encode(),
        "structure.json": encode(structure),
        "terms.json": encode(terms),
        "glossary.json": encode(items),
        "rules.json": encode(handbook(rules)),
    }
    manifest["artifacts"] = {name: sha(content) for name, content in files.items()}
    files["manifest.json"] = encode(manifest)
    write_new_files(args.out, files)
    return manifest


def write_new_files(root, files):
    for name, content in files.items():
        path = root / name
        if path.exists() and path.read_bytes() != content:
            raise ValueError(f"保留已有文件，请另选输出目录：{path}")
    for name, content in files.items():
        path = root / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as dest:
                dest.write(content)


def select_work(inputs):
    """Build a source-only payload. No reference, glossary or review data enter it."""
    manifest = json.loads((inputs / "manifest.json").read_bytes())

    def verified(name):
        data = (inputs / name).read_bytes()
        if sha(data) != manifest["artifacts"][name]:
            raise ValueError(f"输入文件与清单不符：{name}")
        return json.loads(data)

    source = verified("source.json")
    layout = verified("structure.json")
    by_id = {entry["id"]: entry for entry in layout}
    if (
        len(source) != manifest["source"]["units"]
        or len(by_id) != len(layout)
        or len({r["id"] for r in source}) != len(source)
    ):
        raise ValueError("原稿段落清单不一致或段号重复")
    rows = []
    for item in source:
        text = item["zh"]
        if not text.strip() and item.get("table"):
            continue
        for ctrl in reversed(by_id[item["id"]].get("controls", [])):
            at = ctrl["at"]
            if not 0 <= at <= len(text):
                raise ValueError(f"{item['id']} 控制符位置无效")
            sep = "\t" if ctrl["kind"] == "tab" else "\n"
            text = text[:at] + sep + text[at:]
        rows.append({"id": item["id"], "zh": text})
    if not rows:
        raise ValueError("没有可处理的中文段落")
    return manifest["source"]["sha256"], rows


MODES = ("standard", "focused", "research")


def task_mode(root):
    """An unprofiled historical run keeps its original reader protocol."""
    record = root / "work/mode.json"
    if not record.exists():
        return None
    mode = json.loads(record.read_bytes())["mode"]
    if mode not in MODES:
        raise ValueError("未知日译工作模式")
    return mode


def prepare_work(root, *, mode=None, scope=None, thread=None, plan=None, deepseek=None, sakana=None):
    source_hash, rows = select_work(root / "inputs")
    payload = json.dumps(rows, ensure_ascii=False).encode()
    files = {"work/selection.json": payload}
    if not (root / "work/selection.json").exists():
        mode = mode or "standard"
        if mode not in MODES:
            raise ValueError("未知日译工作模式")
        files["work/mode.json"] = json.dumps({"mode": mode}).encode()
    elif mode is not None and mode != task_mode(root):
        raise ValueError("已有任务沿用登记模式，不能改写")
    selected = {
        "source_sha256": source_hash,
        "ids": [r["id"] for r in rows],
        "selection_sha256": sha(payload),
    }
    if any(v is not None for v in (scope, thread, plan, deepseek, sakana)):
        if not all((v or "").strip() for v in (scope, thread)) or not all(
            type(v) is int and v >= 0 for v in (deepseek, sakana)
        ):
            raise ValueError("授权记录须明确指定范围、授权会话和两家请求上限，禁用时明确填 0")
        auth = {
            "scope": scope,
            "thread": thread,
            "plan": plan,
            "source_sha256": source_hash,
            "limits": {"deepseek": deepseek, "sakana": sakana},
            "ids": selected["ids"],
            "selection_sha256": selected["selection_sha256"],
        }
        files["authorization.json"] = json.dumps(auth, ensure_ascii=False, indent=2).encode()
    elif (root / "authorization.json").exists():
        previous = json.loads((root / "authorization.json").read_bytes())
        if any(previous.get(k) != v for k, v in selected.items()):
            raise ValueError("原稿选段与已有授权不一致")
    write_new_files(root, files)
    return selected


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-mode", choices=("inputs", "work"), default="inputs")
    parser.add_argument("--mode", choices=MODES, help="新任务默认为 standard，续跑沿用原登记")
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="inputs 模式为输入目录，work 模式为包含 inputs 的任务根目录",
    )
    for name in ("source", "rules", "glossary"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--select", help="Word 正文段号或文本物理行号，例如 1-3,26-83")
    parser.add_argument("--tables", help="另选 Word 表格编号，例如 1,3")
    parser.add_argument("--roles", help="例如 1=title,2=subtitle,3=author,27=h1")
    parser.add_argument("--sheet")
    parser.add_argument("--english", type=Path)
    parser.add_argument("--english-sha256")
    parser.add_argument("--english-scope")
    parser.add_argument(
        "--english-select", help="英文稿仅部分段落已确认时指定其原始 Word 段号，例如 1-3,15-24"
    )
    parser.add_argument("--scope")
    parser.add_argument("--thread")
    parser.add_argument("--plan")
    parser.add_argument("--deepseek-limit", type=int)
    parser.add_argument("--sakana-limit", type=int)
    args = parser.parse_args()
    provenance = dict(
        scope=args.scope,
        thread=args.thread,
        plan=args.plan,
        deepseek=args.deepseek_limit,
        sakana=args.sakana_limit,
    )
    try:
        if args.output_mode == "work":
            if any(
                value is not None
                for key, value in vars(args).items()
                if key
                not in (
                    "mode",
                    "scope",
                    "thread",
                    "plan",
                    "deepseek_limit",
                    "sakana_limit",
                    "output_mode",
                    "out",
                )
            ):
                parser.error("work 模式仅读取任务根目录下已准备的 inputs，请勿重新指定来源")
            result = prepare_work(args.out, mode=args.mode, **provenance)
        else:
            if args.mode:
                parser.error("--mode 仅用于 --output-mode work")
            if not (args.source and args.rules and args.glossary):
                parser.error("inputs 模式须指定 --source、--rules、--glossary")
            if any(v is not None for v in provenance.values()):
                parser.error("授权记录只能在 work 模式下准备")
            result = prepare(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, BadZipFile, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    cli()
