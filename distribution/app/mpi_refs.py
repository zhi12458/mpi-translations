"""Pin public reference data at task creation. Never download executable code."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from http.client import IncompleteRead
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen
from zipfile import ZipFile

REPO = "zhi12458/mpi-translations"
API = "https://api.github.com/repos/" + REPO
RAW = "https://raw.githubusercontent.com/" + REPO
FILES = {
    "ja": ("manual-20261225.docx", "glossary-20261226.xlsx"),
    "fr": ("法语翻译流程标准202612-V2.pdf", "静心学堂中法术语库-V3.xlsx"),
    "en": ("02 东方译场译文标准/东方译场译文标准_20250310.pdf", "翻译义工入门手册20250517.docx",
           "03 术语库/定稿书目术语库.xlsx", "03 术语库/国际静心学堂中英术语对照手册 Last Update 8.7.25.xlsx",
           "03 术语库/BAICKZ202010.xlsx", "03 术语库/DoT术语库20211003下载自WPS.xlsx"),
}


def read_url(url):
    with urlopen(url, timeout=8) as response:
        data = response.read(16 * 1024 * 1024 + 1)
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("资料超过下载限制")
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def paths(lang):
    return "references/guide" if lang == "en" else f"codex-skills/mpi-translate-{lang}/assets"


def check(lang, files):
    for name, data in zip(FILES[lang], files):
        if name.endswith(".pdf"):
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
                raise ValueError("PDF 不完整")
        else:
            with ZipFile(io.BytesIO(data)) as archive:
                main = "word/document.xml" if name.endswith(".docx") else "xl/workbook.xml"
                if main not in archive.namelist() or archive.testzip():
                    raise ValueError("Office 文件不完整")
    if lang == "ja":
        from prepare import glossary
        glossary(files[1])
    if lang == "fr":
        from terms import load_glossary
        with tempfile.TemporaryDirectory() as temp:
            book = Path(temp) / "terms.xlsx"
            book.write_bytes(files[1])
            load_glossary(book, digest(files[1]))


def snapshot(lang, folder):
    record = json.loads((folder / "version.json").read_bytes())
    data = [(folder / name).read_bytes() for name in FILES[lang]]
    if record["language"] != lang or record["sha256"] != dict(zip(FILES[lang], map(digest, data))):
        raise ValueError("本地资料与任务版本不一致")
    return record, data


def save(folder, record, data):
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        stage = Path(temp) / "refs"
        for name, raw in zip(FILES[record["language"]], data):
            f = stage / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(raw)
        (stage / "version.json").write_bytes(json.dumps(record, ensure_ascii=False, indent=2).encode())
        try:
            stage.rename(folder)
        except OSError:
            if not folder.exists():
                raise
    return snapshot(record["language"], folder)


def update(lang, base, cache):
    # New program/manual pairs must not inherit a different rubric's last-good cache.
    if lang != "en":
        cache = cache / digest((base / FILES[lang][0]).read_bytes())[:16]
    current = cache / "current"
    if current.exists():
        key = current.read_text(encoding="ascii")
        if not re.fullmatch("[0-9a-f]{40}", key):
            raise ValueError("资料缓存版本无效")
        prior, files = snapshot(lang, cache / key)
    else:
        files = [(base / name).read_bytes() for name in FILES[lang]]
        prior = dict(language=lang, commit="bundled", sha256=dict(zip(FILES[lang], map(digest, files))))
    check(lang, files)
    try:
        index = None
        try:
            rev = json.loads(read_url(API + "/git/ref/heads/main"))["object"]["sha"]
        except HTTPError as error:
            if error.code not in (403, 429):
                raise
            # A published, immutable reference set is available without API quota.
            index = json.loads(read_url(RAW + "/main/distribution/reference-index.json"))
            rev = index["commit"]
            if prior["commit"] not in ("bundled", rev):
                # Don't roll back a newer cache to a potentially stale index.
                if any(index["files"][paths(lang) + "/" + n] != prior["sha256"][n]
                       for n in FILES[lang]):
                    return prior, files, "本机版本，GitHub 限流且备用清单与缓存不同"
        if not re.fullmatch("[0-9a-f]{40}", rev):
            raise ValueError("GitHub 版本无效")
        if rev == prior["commit"]:
            return prior, files, "备用清单已核对" if index else "current"
        listings = {}
        fresh = []
        for name, old in zip(FILES[lang], files):
            path = paths(lang) + "/" + name
            if index is not None:
                wanted = index["files"][path]
                data = old if digest(old) == wanted else read_url(f"{RAW}/{rev}/{quote(path)}")
                if digest(data) != wanted:
                    raise ValueError("备用清单校验失败")
                fresh.append(data)
                continue
            directory = path.rsplit("/", 1)[0]
            if directory not in listings:
                url = f"{API}/contents/{quote(directory)}?ref={rev}"
                listings[directory] = {item["path"]: item["sha"] for item in json.loads(read_url(url))
                                       if item["type"] == "file"}
            wanted = listings[directory][path]

            def blob(raw):
                return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()

            data = old if blob(old) == wanted else read_url(f"{RAW}/{rev}/{quote(path)}")
            if blob(data) != wanted:
                raise ValueError("GitHub 文件校验失败")
            fresh.append(data)
    except (OSError, IncompleteRead, ValueError, KeyError, TypeError) as exc:
        return prior, files, "本机版本，远端未确认 " + type(exc).__name__
    check(lang, fresh)
    if lang != "en" and fresh[0] != (base / FILES[lang][0]).read_bytes():
        # Only a publisher declaration for this exact pair can retain the old rubric.
        try:
            policy = json.loads(read_url(f"{RAW}/{rev}/distribution/handbooks.json"))[lang]
        except (OSError, IncompleteRead, KeyError, ValueError, TypeError):
            raise ValueError("手册已变，需核对评分程序") from None
        expected = {"manual": digest(fresh[0]), "rubric": digest((base / FILES[lang][0]).read_bytes())}
        if policy != expected:
            raise ValueError("手册与本机评分程序不匹配，请升级技能")
    record = dict(language=lang, commit=rev, sha256=dict(zip(FILES[lang], map(digest, fresh))))
    if lang != "en":
        record["rubric"] = digest((base / FILES[lang][0]).read_bytes())
    if save(cache / rev, record, fresh)[0] != record:
        raise ValueError("缓存冲突")
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as pointer:
        pointer.write(rev.encode())
    os.replace(pointer.name, current)
    return record, fresh, "备用清单已核对" if index else ("updated" if files != fresh else "current")


def pin(lang, task, base, cache=None):
    dest = task / "mpi-references"
    if dest.exists():
        record, _ = snapshot(lang, dest)
        status = "pinned"
    else:
        record, data, status = update(lang, base, cache or Path.home() / ".mpi-references" / lang)
        record, _ = save(dest, record, data)
    if lang != "en" and record.get("rubric", record["sha256"][FILES[lang][0]]) != digest((base / FILES[lang][0]).read_bytes()):
        raise ValueError("续做需使用该任务原有的评分程序与手册")
    return dict(**record, directory=str(dest.resolve()), status=status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("language", choices=FILES)
    parser.add_argument("task", type=Path)
    parser.add_argument("base", type=Path)
    args = parser.parse_args()
    print(json.dumps(pin(args.language, args.task, args.base), ensure_ascii=False))
