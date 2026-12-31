"""Render an offline comparison from history_ja.compare() and optional editorial notes."""

from html import escape

from scoring import RUBRIC

STYLE = """
:root{color-scheme:light;--paper:#fcfaf4;--ink:#183532;--sub:#516a65;--green:#00665b;
--rule:#cddbd5;--wash:#e9f3ed;--amber:#914718;--warm:#f9ecdf}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.72 -apple-system,BlinkMacSystemFont,
"PingFang SC","Noto Sans CJK SC",sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{max-width:1180px;padding:28px 40px 64px;margin:auto}
header{border-top:4px solid var(--green);padding-top:15px}
.line,nav,.tools,.caption,.head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.line,.caption{justify-content:space-between}
.kicker,summary .code{color:var(--green);font-size:.83rem;letter-spacing:.08em;font-weight:650}
h1,h2{font-family:"Songti SC","Noto Serif CJK SC",serif;line-height:1.35;letter-spacing:.02em}
h1{font-size:clamp(1.75rem,4vw,2.65rem);margin:19px 0 10px}
h2{font-size:1.6rem;margin:0}
h3,p{margin:0}
h3{font-size:1.07rem}
p,li{white-space:pre-line}
.intro{max-width:56em;color:#30524c;font-size:1.08rem}
nav{gap:12px 26px;border-block:1px solid var(--rule);padding:10px 0;margin:22px 0}
a{color:var(--green);text-decoration-thickness:1px;text-underline-offset:4px}
button,input{font:inherit;font-size:.92rem;border:1px solid #a9c0b7;border-radius:6px;background:white;
color:var(--green);padding:7px 13px;min-width:0}
button,summary{cursor:pointer}
button:hover,summary:hover{background:var(--wash)}
:focus-visible{outline:3px solid #bf7728;outline-offset:3px}
section{margin-top:34px;scroll-margin-top:18px}
.caption{margin-bottom:12px}
.caption>span,.muted,small,footer,dt{font-size:.88rem;color:var(--sub)}
.muted{margin:8px 0}
.twins,.quotes{display:grid;gap:14px;grid-template-columns:repeat(2,minmax(0,1fr))}
.panel{background:#fffefa;border:1px solid var(--rule);border-radius:9px;padding:15px;min-width:0}
.panel h3{color:var(--green);padding:0 4px 9px}
.panel .muted{margin:8px 3px 0}
table{border-collapse:collapse;width:100%;table-layout:fixed}
thead{font-size:.85rem;color:var(--sub)}
th,td{text-align:right;border-bottom:1px solid var(--rule);padding:8px 6px;vertical-align:middle}
th:first-child{text-align:left}
td{font-weight:500}
.overview td{font-size:1.22rem}
.overview td:last-child{font-weight:650}
.overview tbody tr:last-child,.breakdown tr>*:last-child{background:var(--wash);color:var(--green)}
.overview tr>*:first-child{width:21%}
.breakdown tr>*:first-child{width:36%}
.breakdown th{font-size:.9rem}
.breakdown small,.overview small{font-weight:400;font-size:.78rem;display:block;line-height:1.45}
.breakdown small.warn,.warn{color:var(--amber)}
.breakdown tbody tr:nth-child(7){border-top:2px solid #6e968c}
.note{padding:13px 18px;border-inline-start:3px solid #bc915b;background:#f6f0e4;margin-top:15px}
.note ul{margin:.4em 0;padding-inline-start:1.2em}
.tools{padding:14px 0;border-block:1px solid var(--rule);margin-top:32px}
.tools input{flex:1 1 240px;color:var(--ink)}
.details{border-top:1px solid var(--rule)}
details{border-bottom:1px solid var(--rule);break-inside:avoid}
summary{display:flex;gap:12px;align-items:baseline;padding:14px 4px;list-style:none}
summary::-webkit-details-marker{display:none}
summary::after{content:"＋";color:var(--green);font-weight:650}
details[open]>summary::after{content:"−"}
summary .code{min-width:5em}
.head{flex:1;min-width:0;gap:6px 12px;align-items:baseline}
.head b{font-weight:550}
.pill{font-size:.8rem;line-height:1.65;padding:2px 8px;border-radius:5px;
color:var(--green);background:var(--wash);font-weight:500}
.pill.warn{color:var(--amber);background:var(--warm)}
.body{padding:0 4px 18px}

.quotes{gap:1px;background:var(--rule);border:1px solid var(--rule);border-radius:6px;overflow:hidden;
grid-template-columns:repeat(auto-fit,minmax(min(225px,100%),1fr))}
.quote{background:#fffefa;padding:14px 16px;min-width:0}
.quote:last-child{background:#f1f7f1}
.quote .line{margin-bottom:6px;font-size:.88rem;color:var(--green)}
[lang=ja]{font-family:"Hiragino Kaku Gothic ProN","Yu Gothic","Noto Sans CJK JP",sans-serif;line-break:strict}
.why{padding:10px 0 2px}
.why b{margin-right:.65em;color:var(--green);font-size:.9em}
footer{margin-top:38px;border-top:1px solid var(--rule);padding-top:16px}
dl{display:grid;grid-template-columns:auto 1fr;gap:5px 16px}
dd{margin:0;font:12px/1.7 ui-monospace,monospace}
[hidden]{display:none!important}
@media(max-width:940px){main{padding:20px 22px 36px}.twins{grid-template-columns:1fr}}
@media(max-width:570px){
main{padding:14px 15px 32px}h2{font-size:1.36rem}nav{gap:7px 11px;font-size:.87rem}
.kicker{font-size:.75rem}.intro{font-size:1rem}.panel{padding:10px 8px}
th,td{padding:7px 3px}.overview td{font-size:1.07rem}.breakdown th{font-size:.79rem}
.breakdown td{font-size:.91rem}.breakdown small{font-size:.7rem}
summary{gap:6px;flex-wrap:wrap}summary .code{min-width:0}.head{order:3;flex-basis:100%}
summary::after{margin-left:auto}.quote{padding:11px 13px}.note{padding:10px 12px}
.tools input{flex-basis:100%}dl{grid-template-columns:1fr}
}
@page{size:A4;margin:16mm}
@media print{
:root{--paper:#fff}body{font-size:10pt;line-height:1.5}main{padding:0}h1{font-size:20pt}h2{font-size:15pt}
nav,button,.tools,summary::after,footer a,.empty{display:none!important}
.twins{grid-template-columns:1fr 1fr;gap:9px}.quotes{grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);grid-template-columns:none}
.quote,.panel{padding:7px}.panel{break-inside:avoid}.quote .line,.panel th,.panel td,.panel small,.muted{font-size:8pt}
th,td{padding:4px 2px}.caption,h3,summary,.records>.muted{break-after:avoid}.caption{margin-bottom:5px}
section{margin-top:16px}summary,.body{padding:7px 0}.body{padding-top:0}.pill,.code{font-size:8pt}
}
"""

SCRIPT = """
const entries=[...document.querySelectorAll('details')], search=document.querySelector('#query');
function filter(){
  const phrase=search.value.trim().toLowerCase();
  for(const row of entries)row.hidden=!row.textContent.toLowerCase().includes(phrase);
  for(const block of document.querySelectorAll('section.records')){
    const count=block.querySelectorAll('details:not([hidden])').length;
    block.querySelector('.empty').hidden=count>0;
    block.querySelector('output').textContent=count;
  }
  document.querySelector('#found').textContent='匹配 '+entries.filter(r=>!r.hidden).length+' 条';
}
if(search){
  search.addEventListener('input',filter);
  document.querySelector('#clear').onclick=()=>{search.value='';filter();search.focus()};
  document.querySelector('#toggle').onclick=()=>{
    const open=entries.some(r=>!r.hidden&&!r.open);
    for(const row of entries)if(!row.hidden)row.open=open;
  };
  filter();
}
let saved;
window.addEventListener('beforeprint',()=>{
  if(saved)return;
  saved=entries.map(r=>r.open);
  if(search){saved.query=search.value;search.value='';filter()}
  for(const row of entries)row.open=true;
});
window.addEventListener('afterprint',()=>{
  if(!saved)return;
  entries.forEach((r,i)=>r.open=saved[i]);
  if(search){search.value=saved.query;filter()}
  saved=null;
});
document.querySelector('#print').onclick=()=>window.print();
"""


def h(value):
    return escape(str(value)) if value is not None else ""


def levels(counts):
    return " · ".join(
        f"{word} {counts[k]}" for k, word in zip("LMS", ("轻微", "明显", "严重")) if counts[k]
    )


def panel(label, reports, *, detail, baseline=None):
    rows = []
    if detail:
        header = ["项目 / 满分", *map(h, reports)]
        for key, (title, weight) in RUBRIC.items():
            n = next(iter(reports.values()))["items"][key]["N"]
            row = f'<th scope="row">{key} {title}<small>满分 {weight} · N={n}</small></th>'
            for report in reports.values():
                item = report["items"][key]
                marks = [levels(item), *(f"{title} {item[k]}" for k, title in
                                         (("P", "偏好"), ("U", "待确认")) if item.get(k))]
                note = " · ".join(filter(None, marks))
                mark = f'<small class="warn">{h(note)}</small>' if note else ""
                value = "N/A" if not n else f"{item['score']:.1f}"
                row += f"<td>{value}{mark}</td>"
            rows.append(f"<tr>{row}</tr>")
        foot = ""
    else:
        header = ["版次", "准确性 / 50", "可读性 / 50", "合计 / 100"]
        for version, report in reports.items():
            flag = "<small>暂定</small>" if report["provisional"] else ""
            if report.get("critical_pending"):
                ids = "、".join(report["critical_pending"])
                flag += f'<small class="warn">关键待确认，未通过 {h(ids)}</small>'
            row = f'<th scope="row">{h(version)}{flag}</th>'
            for key in ("A", "R"):
                note = levels(report["counts"][key]) or "无计分偏差"
                row += f"<td>{report[key]:.1f}<small>{h(note)}</small></td>"
            rows.append(f"<tr>{row}<td>{report['T']:.1f}</td></tr>")
        foot = ""
        if len(reports) > 1:
            old, new = list(reports)[-2:]
            if baseline is not None:
                if baseline not in reports or baseline == new:
                    raise ValueError("Invalid comparison baseline")
                old = baseline
            changes = []
            for k, title in zip("ART", ("准确性", "可读性", "合计")):
                diff = reports[new][k] - reports[old][k]
                changes.append(title + (f" {diff:+.1f}" if diff else "持平"))
            foot = f'<p class="muted">{h(new)} 较 {h(old)}　{"　".join(changes)}</p>'
    columns = "".join(f'<th scope="col">{text}</th>' for text in header)
    return (
        f'<div class="panel"><h3>{label}</h3><table aria-label="{label}">'
        f"<thead><tr>{columns}</tr></thead><tbody>{''.join(rows)}</tbody></table>{foot}</div>"
    )


def tag(text, warn=False):
    return f'<span class="pill{" warn" if warn else ""}">{h(text)}</span>'


def quote(label, text, badge=""):
    return (
        f'<div class="quote"><div class="line"><b>{h(label)}</b>{badge}</div>'
        f'<p lang="ja">{h(text)}</p></div>'
    )


def entry(code, heading, quotes, reason, kind, badge="", extra=""):
    why = f'<p class="why"><b>{kind}</b>{h(reason)}</p>' if reason else ""
    return (
        f'<details><summary><span class="code">{h(code)}</span>'
        f'<span class="head"><b>{h(heading)}</b>{badge}</span></summary>'
        f'<div class="body"><div class="quotes">{quotes}</div>{why}{extra}</div></details>'
    )


def issue(case, names):
    parts = []
    for name in names:
        level, text = case["versions"][name]
        state = case["status"][name]
        badge = state if level == "-" else f"{state} · {level}"
        parts.append(quote(name, text or "此处无对应译文", tag(badge, level not in ("-", "P"))))
    last = names[-1]
    refs = "、".join(map(h, case["refs"])) or "跨版复核补记"
    note = f'<p class="muted">{h(case["key"])}　原评分记录　{refs}</p>'
    if "review" in case:
        review = case["review"]
        for field, title in (("source", "本轮来源"), ("impact", "阅读或原意影响"),
                             ("counterevidence", "反证"), ("reason", "本轮裁决依据")):
            note += f'<p class="why"><b>{title}</b>{h(review[field])}</p>'
    label = f"{case['item']} {RUBRIC[case['item']][0]}"
    summary = tag(f"{last} {case['status'][last]}", case["versions"][last][0] not in ("-", "P"))
    return entry(
        case["unit"],
        case["zh"],
        "".join(parts),
        case["reason"],
        "判定依据",
        tag(label) + summary,
        note,
    )


def records(key, heading, entries, intro):
    return (
        f'<section id="{key}" class="records"><div class="caption"><h2>{heading}</h2>'
        f"<span>显示 <output>{len(entries)}</output> / {len(entries)} 条</span></div>"
        f'<p class="muted">{intro}</p><div class="details">{"".join(entries)}</div>'
        '<p class="empty muted" hidden>本节没有匹配的记录。</p></section>'
    )


def render(result, notes=None):
    """Return a complete UTF-8 HTML document. Never infer a score or a reader response."""
    notes = notes or {}
    title = h(notes.get("title") or "中译日多版审议对照")
    names = list(result["historical"])
    groups = [("各轮审校分", result["historical"])]
    if "paired" in result:
        groups.append(("同口径复算", {name: result["paired"][name] for name in names}))
    overview = "".join(panel(label, data, detail=False, baseline=notes.get("baseline"))
                       for label, data in groups)
    prior = ""
    if result.get("frozen_baseline"):
        name, old = next(iter(result["frozen_baseline"].items()))
        prior = (
            f'<p class="muted">{h(name)} 上轮封存复算　准确性 {old["A"]:.1f}　'
            f'可读性 {old["R"]:.1f}　合计 {old["T"]:.1f}{"（暂定）" if old["provisional"] else ""}。'
            '本轮复算统一复核各版，基线重判产生的分差不计作改译成果。</p>'
        )
    breakdown = "".join(panel(label, data, detail=True) for label, data in groups)
    links = [("scores", "评分总览"), ("items", "十二项明细")]
    sections = []
    if notes.get("focus"):
        links.append(("focus", "重点复测"))
        focus = []
        for row in notes["focus"]:
            if type(row["passed"]) is not bool or not row["quotes"]:
                raise ValueError("Missing focus evidence")
            focus.append(entry(
                row["id"], row["heading"],
                "".join(quote(q["label"], q["text"]) for q in row["quotes"]),
                row["reason"], "对照判断",
                tag("本轮两组均读懂" if row["passed"] else "仍需核对", not row["passed"]),
            ))
        sections.append(records("focus", "重点复测", focus,
            "对照前次误读、本轮可见日文和两组 AI 读者的实际复述。各项单独判定，未计入百分制。"))
    if result.get("cases"):
        links.append(("cases", "跨版疑点"))
        sections.append(
            records(
                "cases",
                "跨版疑点",
                [issue(row, names) for row in result["cases"]],
                "展开查看原文、各版日文和裁决。新增指此前无此偏差，新发现指此前已有、本轮才报。",
            )
        )
    if notes.get("edits"):
        links.append(("edits", "逐句择优"))
        edits = [
            entry(
                e["id"],
                e["zh"],
                "".join(quote(v, e[v]) for v in names if v in e),
                e["reason"],
                "取舍依据",
            )
            for e in notes["edits"]
        ]
        sections.append(
            records("edits", "逐句择优", edits, "按中文原句对照日文摘录，同段不同改动分别列出。")
        )
    if notes.get("recall"):
        links.append(("recall", "读者复述"))
        roles = {"sakana": "普通读者 · Sakana Namazu", "gpt-dharma": "佛法学习者 · GPT"}
        recall = [
            entry(
                e["id"],
                e["question"],
                "".join(quote(label, e[k]) for k, label in roles.items() if e.get(k)),
                e.get("decision"),
                "核对意见",
            )
            for e in notes["recall"]
        ]
        sections.append(
            records(
                "recall",
                "读者复述",
                recall,
                "AI 读者独立阅读日文后的反馈，另供判断理解情况。此项不计入百分制。",
            )
        )
    nav = "".join(f'<a href="#{key}">{label}</a>' for key, label in links)
    tools = (
        """<div class="tools"><input type="search" id="query" aria-label="检索各条记录"
placeholder="搜索段号、中文、日文或审议意见"><button id="clear">清除</button>
<button id="toggle">展开 / 收起全部</button><span id="found" class="muted" role="status"></span></div>"""
        if sections
        else ""
    )
    limits = ""
    if notes.get("caveats"):
        items = "".join(f"<li>{h(line)}</li>" for line in notes["caveats"])
        limits = f'<aside class="note"><b>审阅提示</b><ul>{items}</ul></aside>'
    hashes = "".join(f"<dt>{h(v)} 日文及注音</dt><dd>{h(result['targets'][v])}</dd>" for v in names)
    if "adjudicator" in result:
        hashes += f'<dt>本轮独立复核会话</dt><dd>{h(result["adjudicator"])}</dd>'
    method = (
        "同口径复算将各轮疑点逐版回查，沿用原手册。两组分数分开保留，复算不改变审校结论。"
        if "paired" in result
        else "仅列各轮审校分，未作同口径复算。"
    )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>{STYLE}</style></head><body><main id="top"><header><div class="line">
<span class="kicker">MPI　中译日　／　多版审议</span><button id="print">打印全文</button></div>
<h1>{title}</h1><p class="intro">{h(notes.get("intro"))}</p></header><nav>{nav}</nav>
<section id="scores"><div class="caption"><h2>评分总览</h2><span>{h(result["rule_version"])}</span></div>
<div class="twins overview">{overview}</div>{prior}<p class="muted">{method}</p>{limits}</section>
<section id="items"><div class="caption"><h2>十二项明细</h2><span>按原文确定适用范围</span></div>
<div class="twins breakdown">{breakdown}</div><p class="muted">N 为适用单元数。轻微、明显、严重偏差分别记作 L、M、S。
同项目同单元取最高程度，跨项合计。手册分档计分，同分也可能对应不同数量的偏差。待确认和表达偏好不扣分。</p></section>
{tools}{"".join(sections)}<footer><div class="line"><b>版本核验 · SHA-256</b><a href="#top">回到顶部</a></div>
<dl><dt>手册</dt><dd>{h(result["manual_sha256"])}</dd><dt>原文与适用范围</dt><dd>{h(result["scope_sha256"])}</dd>
{hashes}</dl></footer></main><script>{SCRIPT}</script></body></html>"""
