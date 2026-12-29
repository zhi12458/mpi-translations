"""Read a local V3 Chinese–French glossary and trace exact term matches."""

import argparse
import hashlib
import json
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook


# Domain, sheet title, header row, column names in the supplied V3 workbook.
FRENCH = "法语定稿（Français）"
SHEETS = {
    "lesson": ("同喜班59课", 5, ("课次", "中文课名", "手册英语课名", FRENCH)),
    "mpi": ("MPI机构与项目", 5, ("中文术语", "英语原录", FRENCH)),
    "handbook": ("学员手册术语", 5, ("中文术语", "英语参考", FRENCH)),
    "dharma": ("佛教与定稿书目", 3, ("中文术语", "英语原录", FRENCH)),
}


@dataclass
class Glossary:
    workbook_sha256: str
    by_term: dict[str, list[dict]]
    sheet_rows: dict[str, int]

    def summary(self) -> dict:
        return {
            "workbook_sha256": self.workbook_sha256,
            "sheet_rows": self.sheet_rows,
            "rows": sum(self.sheet_rows.values()),
            "distinct_terms": len(self.by_term),
            "multiple_french_forms": sum(
                len({r["french"] for r in records}) > 1 for records in self.by_term.values()
            ),
        }


def load_glossary(path: str | Path, expected_sha256: str | None = None) -> Glossary:
    """Hash and parse the same immutable byte snapshot. Never evaluate formulas."""
    data = Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise ValueError(f"术语库 SHA-256 不匹配，实际为 {digest}")
    book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    g = Glossary(digest, {}, {})
    try:
        for domain, (sheet, line, headers) in SHEETS.items():
            if sheet not in book.sheetnames:
                raise ValueError(f"缺少工作表 {sheet}")
            rows = book[sheet].iter_rows(min_row=line, max_col=len(headers))
            if tuple(c.value for c in next(rows, ())) != headers:
                raise ValueError(f"{sheet} 第 {line} 行与 V3 表头不符")
            count = 0
            for number, row in enumerate(rows, line + 1):
                if all(c.value is None for c in row):
                    continue
                zh, en, fr = row[-3:]
                if any(c.data_type in ("f", "e") for c in row):
                    raise ValueError(f"{sheet} 第 {number} 行含公式或错误值")
                if not all(isinstance(c.value, str) and c.value.strip() for c in (zh, fr)):
                    raise ValueError(f"{sheet} 第 {number} 行缺少有效中法文本")
                g.by_term.setdefault(zh.value.strip(), []).append({
                    "domain": domain, "sheet": sheet, "row": number, "cell": fr.coordinate,
                    "english_reference": en.value, "french": fr.value.strip(),
                })
                count += 1
            if not count:
                raise ValueError(f"{sheet} 缺少术语数据")
            g.sheet_rows[sheet] = count
    finally:
        book.close()
    return g


def lookup(g: Glossary, term: str, domain: str | None = None, context: str = "") -> dict:
    """The caller classifies the occurrence in context. Never infer a sense from a keyword."""
    term = term.strip()
    if not term:
        raise ValueError("中文词目不能为空")
    if domain is not None and domain not in SHEETS:
        raise ValueError(f"未知术语分类 {domain}")
    records = g.by_term.get(term, [])
    preferred = [r for r in records if domain is None or r["domain"] == domain]
    forms = {r["french"] for r in preferred}
    candidate = next(iter(forms)) if len(forms) == 1 else None
    if not records:
        status, reason = "not_found", "无完全匹配的中文词目"
    elif not preferred:
        status, reason = "human_review", "仅其他表命中，需核实是否适用"
    elif candidate is None:
        status, reason = "human_review", "同等优先级有多种译法，需按中文语境核实"
    elif any(mark in candidate for mark in "/／;；\n"):
        candidate = None
        status, reason = "human_review", "单元格可能包含多项，需核实适用范围"
    else:
        status, reason = "candidate", "优先范围内仅一种写法，使用前仍须核对语境"
    return {
        "workbook_sha256": g.workbook_sha256, "term": term, "domain": domain,
        "context": context, "status": status, "reason": reason, "candidate": candidate,
        "candidates": sorted(records, key=lambda r: domain is not None and r["domain"] != domain),
    }


def main():
    parser = argparse.ArgumentParser(description="只读核对中法术语库 V3，按中文词目查证出处。")
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument("--sha256", help="预期的工作簿 SHA-256")
    parser.add_argument("--term", help="中文词目。省略时仅输出统计。")
    parser.add_argument("--domain", choices=SHEETS, help="按当前中文语境选定的专表")
    parser.add_argument("--context", default="", help="中文语境说明，随查询结果留证")
    args = parser.parse_args()
    if args.term is None and (args.domain or args.context):
        parser.error("--domain 和 --context 只能随 --term 使用")
    try:
        glossary = load_glossary(args.workbook, args.sha256)
        result = (glossary.summary() if args.term is None
                  else lookup(glossary, args.term, args.domain, args.context))
    except (OSError, BadZipFile, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
