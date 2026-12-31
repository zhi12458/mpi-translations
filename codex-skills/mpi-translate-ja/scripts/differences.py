"""Produce an offline, printable, versioned Japanese backtranslation report."""

import argparse
import json
import re
from collections import Counter
from difflib import SequenceMatcher
from hashlib import sha256
from html import escape
from pathlib import Path

FIELDS = ("id", "zh", "ja", "gpt", "deepseek", "kind", "reason", "action", "version", "rechecked")
LABELS = {
    "ja": "日文译稿",
    "gpt": "GPT 回译",
    "deepseek": "DeepSeek Pro 回译",
    "kind": "差异分类",
    "reason": "判断依据",
    "action": "处理决定",
    "rechecked": "复核记录",
}


def validate(versions):
    """Never infer reuse of a missing result from an earlier version."""
    if not versions:
        raise ValueError("至少需要一个版本")
    known = set()
    for i, rows in enumerate(versions):
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"第 {i + 1} 份输入须为非空数组")
        ids = set()
        for j, r in enumerate(rows):
            if not isinstance(r, dict) or any(not isinstance(r.get(k), str) for k in FIELDS):
                raise ValueError(f"第 {i + 1} 版第 {j + 1} 行缺少字段或含非字符串值")
            if not all(r[k].strip() for k in ("id", "zh", "version")) or r["id"] in ids:
                raise ValueError(f"第 {i + 1} 版第 {j + 1} 行缺少段号、原文、版本或段号重复")
            if r["version"] != rows[0]["version"]:
                raise ValueError("单份文件包含不同版本")
            ids.add(r["id"])
        version = rows[0]["version"]
        if version in known:
            raise ValueError(f"版本名重复 {version}")
        known.add(version)
        if i and [(r["id"], r["zh"]) for r in rows] != [(r["id"], r["zh"]) for r in versions[0]]:
            raise ValueError(f"{version} 中文原文、段号或顺序与首版不一致")


def _value(text):
    return escape(text) if text.strip() else '<span class="empty">未提供</span>'


def _revision(before, after):
    """Display additions and removals separately from the two verbatim reading panes."""
    old, new = [], []
    if max(len(before), len(after)) > 2500:
        before, after = before.splitlines(keepends=True), after.splitlines(keepends=True)
    for op, a, b, x, y in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        left, right = escape("".join(before[a:b])), escape("".join(after[x:y]))
        if left:
            old.append(left if op == "equal" else f"<del>{left}</del>")
        if right:
            new.append(right if op == "equal" else f"<ins>{right}</ins>")
    return (
        '<details class="revision"><summary>查看相对上一版的日文修订</summary><div class="pair">'
        '<div><h4>上一版</h4><p lang="ja">' + "".join(old) + "</p></div>"
        '<div><h4>本版</h4><p lang="ja">' + "".join(new) + "</p></div></div></details>"
    )


def _edition_evidence(previous, row):
    """Check literal claims in adjudication without inferring the cause of an issue."""
    before, after = (re.sub(r"〔[^〕]*〕", "", r["ja"]) for r in (previous, row))
    quotes = re.findall(r"「([^「」\n]{2,80})」", row["reason"] + "\n" + row["action"])
    notes = []
    for raw in dict.fromkeys(quotes):
        q = re.sub(r"〔[^〕]*〕", "", raw)
        if not q or q not in after:
            continue  # e.g. a proposed replacement
        if before.find(q) != before.rfind(q) or after.find(q) != after.rfind(q):
            status = "多处出现，须核位置"
        else:
            status = "两稿均见" if q in before else "仅本稿检出"
        notes.append(f"「{escape(q)}」{status}")
    if not notes:
        return ""
    return "<p>相邻两稿同段引文核对（忽略注音，不判定成因）　" + "；".join(notes) + "</p>"


def _chapter(versions, n):
    rows = versions[n]
    prior = versions[n - 1] if n else None
    name = escape(rows[0]["version"])
    counts = Counter()
    cards = []
    for j, r in enumerate(rows):
        kind = r["kind"].strip() or "未分类"
        missing = [label for key, label in LABELS.items() if not r[key].strip()]
        changed = bool(prior and r["ja"] != prior[j]["ja"])
        counts["changed"] += changed
        counts["missing"] += bool(missing)
        versions_nav = (
            "".join(
                f'<a href="#v{i + 1}-p{j + 1}"'
                + (' aria-current="true"' if n == i else "")
                + ">"
                + escape(v[0]["version"])
                + "</a>"
                for i, v in enumerate(versions)
            )
            if len(versions) > 1
            else ""
        )
        note = '<p class="empty">缺少' + "、".join(missing) + "</p>" if missing else ""
        decision = (
            "<dt>本版裁决</dt><dd>" + _value(r["resolution"]) + "</dd>"
            if r.get("resolution") else ""
        )
        diff = _revision(prior[j]["ja"], r["ja"]) if changed else ""
        flag = '<span class="flag">日文有修订</span>' if changed else ""
        cards.append(f"""
<article id="v{n + 1}-p{j + 1}" tabindex="-1" data-kind="{escape(kind)}" data-changed="{int(changed)}" data-missing="{int(bool(missing))}">
  <header><h3>{escape(r["id"])}</h3><span class="kind">{escape(kind)}</span>{flag}
    <div class="versions" aria-label="同段其他版本">{versions_nav}</div></header>
  {note}
  <div class="pair original">
    <div><h4>中文原文</h4><p>{escape(r["zh"])}</p></div>
    <div><h4>日文译稿</h4><p lang="ja">{_value(r["ja"])}</p></div>
  </div>
  {diff}
  {_edition_evidence(prior[j], r) if prior else ""}
  <div class="pair backs">
    <div><h4>GPT 回译</h4><p>{_value(r["gpt"])}</p></div>
    <div><h4>DeepSeek Pro 回译</h4><p>{_value(r["deepseek"])}</p></div>
  </div>
  <dl>
    <dt>判断依据</dt><dd>{_value(r["reason"])}</dd>
    <dt>审校意见</dt><dd>{_value(r["action"])}</dd>
    {decision}
    <dt>复核记录</dt><dd>{_value(r["rechecked"])}</dd>
  </dl>
</article>""")
    summary = f"共 {len(rows)} 段"
    if prior:
        summary += f"　较上一版有 {counts['changed']} 段日文变动"
    if counts["missing"]:
        summary += f"　{counts['missing']} 段有缺项"
    digest = sha256(
        json.dumps(
            [{k: r[k] for k in FIELDS} for r in rows], ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()
    return f"""<section data-edition="{n + 1}">
<h2>{name} <small>{summary}</small></h2>
{"".join(cards)}
<footer>本版审议记录 SHA-256 <code>{digest}</code></footer>
</section>"""


STYLE = """
:root{--paper:#f8f7f2;--ink:#202f30;--muted:#526568;--teal:#155d57;--line:#d9dfda;--warm:#94511d;
 --sans:system-ui,"PingFang SC","Microsoft YaHei",sans-serif;
 --serif:"Songti SC","Source Han Serif SC","Noto Serif CJK SC",serif}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--paper);font:15px/1.65 var(--sans)}
[hidden],.interactive{display:none!important}a{color:var(--teal);text-underline-offset:3px}
:focus-visible{outline:3px solid #c68131;outline-offset:3px}
.wrap{width:min(96%,1460px);margin:auto;padding-inline:clamp(8px,2vw,32px)}
.mast{border-top:6px solid var(--teal);padding:36px 0 24px}
.mast small{font-weight:650;color:var(--teal);letter-spacing:.13em}
h1,h2,h3,h4,p,dl,dd{margin:0}
h1{font:650 clamp(26px,3.5vw,40px)/1.45 var(--serif);margin:6px 0 8px;letter-spacing:.035em}
.mast p{color:var(--muted);max-width:56em}
form{border-block:1px solid var(--line);background:var(--paper);padding:12px 0;position:sticky;top:0;z-index:2}
form.ready{display:flex!important;flex-wrap:wrap;gap:10px;align-items:end}
label{display:grid;gap:3px;font-size:13px;color:var(--muted);max-width:100%}
label.search{flex:1;min-width:170px}
input,select,button{font:14px var(--sans);color:var(--ink);background:#fff;border:1px solid #aebdb9;border-radius:6px;padding:8px 11px;min-height:40px;max-width:100%}
select{max-width:220px}button{cursor:pointer}button:hover{border-color:var(--teal)}button.print{background:var(--teal);border-color:var(--teal);color:white}
output{display:block;font-size:14px;color:var(--teal);margin:12px 0 8px}
.layout{display:grid;grid-template-columns:195px minmax(0,1fr);gap:26px;align-items:start;margin-bottom:38px}
nav{position:sticky;top:108px;max-height:calc(100vh - 134px);overflow:auto;padding:3px 7px 8px 0}
nav strong{display:block;font-size:13px;color:var(--muted);margin:0 8px 8px}
nav a{display:block;padding:6px 8px;border-radius:5px;text-decoration:none;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--muted);font-size:13px}
nav b{color:var(--teal);font-weight:650;font-variant-numeric:tabular-nums;margin-right:7px}
nav a:hover,nav a.active{background:#dfece4;color:var(--ink)}
h2{font-size:18px;display:flex;gap:14px;align-items:baseline;flex-wrap:wrap;padding-block:2px 12px}
h2 small{color:var(--muted);font-size:14px;font-weight:400}
article{scroll-margin-top:110px;background:white;border:1px solid var(--line);border-radius:10px;margin-bottom:22px;overflow-wrap:anywhere}
article:target{border-color:var(--teal)}
article header{display:flex;gap:10px;align-items:center;flex-wrap:wrap;border-bottom:1px solid var(--line);padding:13px 22px}
h3{font-size:16px;font-variant-numeric:tabular-nums;color:var(--teal)}
.kind,.flag{font-size:13px;padding:2px 9px;border-radius:5px;background:#e7f1ed;color:var(--teal)}
.flag{background:#f9edde;color:var(--warm)}
.versions{margin-left:auto;display:flex;gap:5px;flex-wrap:wrap}
.versions a{font-size:13px;padding:1px 7px;border-radius:5px;text-decoration:none}
.versions a[aria-current]{background:var(--teal);color:white}.versions a:hover{text-decoration:underline}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
.pair>div{padding:19px 22px}.pair>div+div{border-left:1px solid var(--line)}
h4,dt{font-size:13px;letter-spacing:.04em;font-weight:650;color:var(--teal)}
.pair h4{margin:0 0 5px}.pair p,dd{white-space:pre-wrap}
.pair p{line-height:1.88}
.original p{font:17px/1.93 var(--serif)}
p[lang=ja],.original p[lang=ja]{font-family:"Hiragino Mincho ProN","Yu Mincho","Noto Serif CJK JP",serif;line-break:strict}
.backs,.revision{background:#f5f8f6;border-block:1px solid var(--line)}
.backs h4{color:var(--muted)}
dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:7px 18px;padding:18px 22px}
dt{line-height:1.9}dd:last-child{font-size:14px;color:var(--muted)}
.revision{background:#fcf9f3;border-bottom:none}
.revision summary{cursor:pointer;font-size:14px;color:var(--warm);padding:9px 22px}
.revision .pair>div{padding-top:4px}
ins{background:#daefe3;text-decoration:none}del{background:#fbe1dd}
.empty{color:#8b3b19}p.empty{padding:10px 22px}
footer{padding-bottom:20px;color:var(--muted);font-size:12px;overflow-wrap:anywhere}
@media(max-width:1090px){form{position:static}article{scroll-margin-top:12px}nav{top:10px;max-height:96vh}.layout{grid-template-columns:150px minmax(0,1fr);gap:16px}}
@media(max-width:860px){.layout{display:block}nav{display:none}.pair{display:block}.pair>div+div{border-left:0;border-top:1px solid var(--line)}
.pair>div,dl,article header{padding:14px 16px}.mast{padding-block:20px 14px}}
@page{size:A4;margin:15mm 14mm}
@media print{
 body{background:white;font-size:10pt}.wrap{width:auto;padding:0}
 nav,form.ready,form,.versions,.revision,noscript{display:none!important}
 .mast{padding-block:2mm;border-top-width:2pt}.mast small{font-size:8pt}h1{font-size:17pt}h2{font-size:12pt}
 .layout{display:block}.layout,article{margin-bottom:4mm}
 article{border:0;border-radius:0;border-top:1pt solid var(--teal);break-inside:avoid-page}
 article header,.pair>div,dl{padding:2mm 1.5mm}
 header,h2,h4,dt{break-after:avoid}
 .pair{display:block}.pair>div+div{border-left:0;border-top:.3pt solid var(--line)}
 .pair p,.original p,dd,dd:last-child{font-size:10pt;line-height:1.6;widows:2;orphans:2}
 .pair h4,dt{font-size:9pt;margin:0}.backs{background:white}
 dl{display:block}dt{float:left;clear:left}dd{margin-left:21mm}
 footer{font-size:7pt}output,.mast p,h2 small{font-size:9pt}
}
"""


SCRIPT = """
'use strict';
const $ = id => document.getElementById(id);
const sections = Array.from(document.querySelectorAll('[data-edition]'));
const nav = Array.from(document.querySelectorAll('nav a'));
const edition = $('edition'), filter = $('kind'), scope = $('status'), query = $('query');
const normalize = text => text.normalize('NFKC').toLowerCase().replace(/\\s+/g, '');
function clearFilters(){
  filter.value = ''; scope.value = ''; query.value = '';
}
function refresh(){
  const current = sections.find(s => s.dataset.edition === edition.value);
  sections.forEach(s => { s.hidden = s !== current; });
  const rows = current.querySelectorAll('article');
  const needle = normalize(query.value);
  let shown = 0;
  rows.forEach((row, i) => {
    const matches = (!filter.value || filter.value === row.dataset.kind)
      && (!scope.value || row.dataset[scope.value] === '1')
      && (!needle || Array.from(row.querySelectorAll('h3,.kind,.original,.backs,dl'))
        .some(node => normalize(node.textContent).includes(needle)));
    row.hidden = !matches;
    nav[i].hidden = !matches;
    nav[i].href = '#' + row.id;
    if(matches) shown++;
  });
  const terms = [filter.value, scope.value && scope.selectedOptions[0].textContent,
                 query.value && '查找「' + query.value + '」'].filter(Boolean);
  $('summary').textContent = '显示 ' + shown + ' / ' + rows.length + ' 段' +
    (terms.length ? '　' + terms.join(' · ') : '') + (shown ? '' : '　请调整筛选条件。');
}
function jump(){
  const id = window.location.hash.slice(1);
  const row = $(id);
  if (!row || row.tagName !== 'ARTICLE') return;
  edition.value = row.closest('section').dataset.edition;
  if (row.hidden) clearFilters();
  refresh();
  if(row.hidden){ clearFilters(); refresh(); }
  nav.forEach(a => a.classList.toggle('active', a.hash === '#' + id));
  row.focus({preventScroll:true});
  row.scrollIntoView({block:'start'});
}
$('controls').classList.add('ready');
$('controls').addEventListener('submit', event => event.preventDefault());
$('reset').addEventListener('click', () => { clearFilters(); refresh(); });
$('print').addEventListener('click', () => window.print());
edition.addEventListener('change', () => { clearFilters(); refresh(); });
[filter, scope].forEach(el => el.addEventListener('change', refresh));
query.addEventListener('input', refresh);
window.addEventListener('hashchange', jump);
refresh(); jump();
"""


def render(versions):
    validate(versions)
    editions = "".join(
        f'<option value="{i + 1}">{escape(rows[0]["version"])}</option>'
        for i, rows in reversed(list(enumerate(versions)))
    )
    kinds = Counter(row["kind"].strip() or "未分类" for rows in versions for row in rows)
    options = "".join(f'<option value="{escape(k)}">{escape(k)}</option>' for k in kinds)
    index = "".join(
        f'<a href="#v{len(versions)}-p{i}"><b>{escape(r["id"])}</b>{escape(r["zh"][:22])}</a>'
        for i, r in enumerate(versions[0], 1)
    )
    content = "".join(_chapter(versions, n) for n in reversed(range(len(versions))))
    return f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>双模型回译差异报告 · MPI 中译日</title><style>{STYLE}</style></head>
<body><div class="wrap">
<header class="mast"><small>MPI　中译日　／　审议用稿</small>
<h1>双模型回译差异报告</h1>
<p>对照中文原文与日文译稿，结合两份独立回译核查疑点。每段的处理决定以中文原意和日文实际表达为依据。</p></header>
<noscript>当前按最新版本在前的顺序展示全部记录。可使用浏览器查找功能定位段号。</noscript>
<form id="controls" class="interactive">
<label>译稿版本<select id="edition">{editions}</select></label>
<label>差异分类<select id="kind"><option value="">全部分类</option>{options}</select></label>
<label>对照范围<select id="status"><option value="">全部段落</option>
<option value="changed">本版日文有修订</option><option value="missing">记录有缺项</option></select></label>
<label class="search">查找段号或文字<input id="query" type="search" placeholder="原文、译文、回译或意见"></label>
<button type="button" id="reset">清除筛选</button><button type="button" class="print" id="print">打印当前结果</button>
</form>
<output id="summary" aria-live="polite"></output>
<div class="layout"><nav aria-label="原段定位"><strong>按原段定位</strong>{index}</nav>
<main>{content}</main></div></div>
<script>{SCRIPT}</script></body></html>"""


def load_version(path):
    rows = json.loads(path.read_text(encoding="utf-8"))
    sidecar = path.with_name("decisions.json")
    if path.name != "differences.json" or not sidecar.exists():
        return rows
    from scoring import make_scope
    from stages import visible

    data = json.loads(sidecar.read_text(encoding="utf-8"))
    target = json.loads(path.with_name("target.json").read_text(encoding="utf-8"))
    if data["target_sha256"] != make_scope(target)["target_sha256"] or [
        (r["id"], r["zh"], r["ja"]) for r in rows
    ] != [(r["id"], r["zh"], visible(r)) for r in target]:
        raise ValueError("本地裁决与回译对照表版本不符")
    for row in rows:
        row["resolution"] = data.get("resolutions", {}).get(row["id"], "")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("versions", type=Path, nargs="+", help="按从旧到新的顺序提供逐段 JSON 文件")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.resolve() in {p.resolve() for p in args.versions}:
        parser.error("输出路径不能与输入相同")
    html = render([load_version(p) for p in args.versions])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
