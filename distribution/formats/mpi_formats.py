"""Local, source-bound format bridge. No credentials, models, or network calls."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import zipfile

import mpi_handout
import mpi_mind
import mpi_slides

MODULE = {".docx": mpi_handout, ".xmind": mpi_mind, ".pptx": mpi_slides}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)


def read(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("重複欄位")
        return obj
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def convert(source, work, soffice):
    with TemporaryDirectory() as tmp:
        subprocess.run([soffice, "-env:UserInstallation=" + Path(tmp).resolve().as_uri(),
                        "--headless", "--convert-to", "pptx", "--outdir", work, source],
                       timeout=240, check=True)
    path = work / "original.pptx"
    if not zipfile.is_zipfile(path):
        raise ValueError("請用 PowerPoint 另存 PPTX，核對頁面、動畫及媒體後重試")
    return path


def index(path, keep):
    rows = MODULE[path.suffix].extract(path)
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("無可譯文字或定位重複")
    if not isinstance(keep, dict) or keep.keys() - {r["id"] for r in rows}:
        raise ValueError("保留範圍不明")
    blocks = []
    for row in rows:
        if row["id"] in keep:
            if not isinstance(keep[row["id"]], str) or not keep[row["id"]].strip():
                raise ValueError("保留項須有依據")
            continue
        row["block"] = f"P{len(blocks)+1:03d}"
        blocks.append(dict(id=row["block"], kind="paragraph", zh=row["text"]))
    if not blocks:
        raise ValueError("沒有選取翻譯內容")
    return rows, blocks


def prepare(lang, source, work, keep=None, soffice="soffice"):
    ext = source.suffix.lower()
    if ext not in (*MODULE, ".ppt") or (lang == "en" and ext == ".docx"):
        raise ValueError("僅處理法日輔材 DOCX、三語 PPT/PPTX 和 XMind。英語輔材採用 SM-RG。")
    work.mkdir(parents=True, exist_ok=False)
    original = work / ("original" + ext)
    shutil.copyfile(source, original)
    if digest(original) != digest(source):
        raise ValueError("原件已更改")
    path = convert(original, work, soffice) if ext == ".ppt" else original
    keep = {} if keep is None else keep
    rows, blocks = index(path, keep)
    save(work / "blocks.json", blocks)
    # The language-specific tools use the same ordered paragraph IDs.
    if lang == "ja":
        from docx import Document
        doc = Document()
        for b in blocks:
            doc.add_paragraph(b["zh"])
        doc.save(work / "source.docx")
    sources = [original, path, work / "blocks.json"]
    if lang == "ja":
        sources.append(work / "source.docx")
    save(work / "inventory.json", dict(language=lang, file=path.name, keep=keep,
         hashes={f.name: digest(f) for f in sources}, rows=rows))
    return blocks


def japanese(row, handout):
    text = row["ja"]
    if not row.get("ruby"):
        return text
    from word_ja import readings
    for pos, base, rt in reversed(readings(row)):
        visible = f"｜{base}《{rt}》" if handout else f"{base}〔{rt}〕"
        text = text[:pos] + visible + text[pos + len(base):]
    return text


def render(work, target, out):
    inventory = work / "inventory.json"
    info = read(inventory)
    lang = info["language"]
    path = work / info["file"]
    for name, sha in info["hashes"].items():
        if Path(name).name != name or digest(work / name) != sha:
            raise ValueError("原件或轉錄已變更")
    if path.name != info["file"] or path.name not in info["hashes"]:
        raise ValueError("原件不符")
    rows, blocks = index(path, info["keep"])
    if rows != info["rows"] or blocks != read(work / "blocks.json"):
        raise ValueError("原文位置或範圍變更")
    raw = target.read_bytes()
    data = read(target)
    values = data["rows"] if isinstance(data, dict) else data
    if len(values) != len(blocks):
        raise ValueError("譯文缺段或多段")
    aligned = {}
    for b, row in zip(blocks, values):
        zh = b["zh"]
        if lang == "ja":
            # prepare.py stores inline controls separately, as offsets.
            zh = zh.replace("\t", "").replace("\n", "").replace("\r", "")
        if row["id"] != b["id"] or row["zh"] != zh or not isinstance(row[lang], str) or not row[lang].strip():
            raise ValueError("譯文順序、原文或語種不符 " + b["id"])
        aligned[b["id"]] = japanese(row, path.suffix == ".docx") if lang == "ja" else row[lang]
    mapped = {r["id"]: aligned[r["block"]] if "block" in r else r["text"] for r in rows}
    if out.exists() or out.is_symlink():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        MODULE[path.suffix].render(path, mapped, stage, lang)
        if raw != target.read_bytes() or digest(path) != info["hashes"][path.name]:
            raise ValueError("製作期間原文或譯文已更改")
        files = {p.relative_to(stage).as_posix(): digest(p) for p in stage.rglob("*") if p.is_file()}
        if not files:
            raise ValueError("沒有產物")
        save(stage / "format-check.json", dict(language=lang, format_only=True,
             sources=info["hashes"], inventory=digest(inventory), target=digest(target),
             artifacts=files, visual_review="pending", human_approval="pending"))
        stage.rename(out)
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="cmd")
    p = commands.add_parser("prepare")
    p.add_argument("lang", choices=("fr", "ja", "en"))
    p.add_argument("source", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--keep", type=Path)
    p.add_argument("--soffice", default="soffice")
    p = commands.add_parser("render")
    p.add_argument("work", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("out", type=Path)
    a = parser.parse_args()
    if a.cmd == "prepare":
        print(len(prepare(a.lang, a.source, a.work, read(a.keep) if a.keep else None, a.soffice)), "blocks")
    else:
        print(json.dumps(render(a.work, a.target, a.out), ensure_ascii=False))
