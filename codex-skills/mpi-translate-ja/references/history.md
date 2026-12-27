# 多版同口径复核

各版先独立审阅、裁决和[评分](scoring.md)，再做此步。新一版的审阅者不接触前几版的分数和台账。保留每版原始百分制与准入结论。另列同口径复算，解释分差可能来自哪一处改文、哪一次发现或分档变化。复算不改变任何一版的审校状态，不能代替独立复核或人工审定。

## 操作

从项目根目录按实际顺序传入连续版本。若只需历史分和发现清单，省略 `--template` 与 `--ledger`。脚本仅读取本地资料，输出 JSON 到标准输出。用空闲文件名保留已核实的台账。

```sh
H=codex-skills/mpi-translate-ja/scripts/history_ja.py
"$PY" "$H" "$ROOT" v2 v3 v4 --template > "$ROOT/work/cases-draft.json"
# 逐个核对并另存为 cases-reviewed.json
"$PY" "$H" "$ROOT" v2 v3 v4 --ledger "$ROOT/work/cases-reviewed.json" > "$ROOT/work/history.json"
```

正式流程使用 `versions/<版号>/target.json`、`score.json` 和实际审校证据，按 `work/approved.json` 恢复语义单元。如已导出 `aligned.json`，同时对照可见正文。仅使用评分工具时，每版放入带相同语义单元的 `aligned.json` 和 `scoring.py` 生成的 `score.json`。适用范围有特例时传同一份 `--applicability`。手册、原文、语义及适用范围、分数或版本链不符时先核查原记录。

## 接续已复算的基线

本次底稿若已有上轮同口径复算，请在制表和复核时都传入上轮的完整 `history.json`。独立评分可能漏掉后来才发现的旧问题。尤其要保留上次匿名复核新增且没有独立评分序号的记录，逐项检查改稿后是否仍存在。

```sh
PRIOR="$ROOT/versions/v4/history.json"
"$PY" "$H" "$ROOT" v4 v5 --prior-history "$PRIOR" --template > "$ROOT/work/v5-draft.json"
# 核实并另存为 v5-reviewed.json
"$PY" "$H" "$ROOT" v4 v5 --prior-history "$PRIOR" --ledger "$ROOT/work/v5-reviewed.json" > "$ROOT/versions/v5/history.json"
```

Python 调用 `compare` 时用 `prior_history=load(PRIOR)` 传入同一份对象。程序先核对手册、适用范围、底稿、评分及上次复算，再将基线仍计分的问题排在模板开头。保留顶层 `prior_history_sha256`、每行的 `prior_key`、`prior_reason`、基线引句和基线引用。每个旧根因都须填本轮 `reason` 和新版引句、等级。新版独立评分命中同一根因时，将对应的 `refs` 合并到旧项，再删去多余的新版行。重新查证判定旧项应排除时，保留原引句，基线等级改为 `-`，写明新的判断依据。新发现按下文另行登记。未启用此选项的旧台账仍可按原方式复算。

## 逐条核实

保留模板的 `targets`、`scope_sha256` 和 `reports`，分别绑定译文含注音、原文范围和各版评分文件。每条记录按同一原文单元、具体日文引句和偏差原因对齐。切勿仅凭相同问题编号合并。以下仅为格式示例。

```json
{
  "key": "K01",
  "item": "A1",
  "unit": "P001.1",
  "refs": ["v3:2"],
  "reason": "原文要求稍等，前两版都只表示很快，到第三版才被标出。第四版恢复了请求。",
  "versions": {
    "v2": ["L", "すぐです。"],
    "v3": ["L", "すぐです。"],
    "v4": ["-", "少々お待ちください。"]
  }
}
```

- 每项 `refs` 指向各版 `score.json` 中 `issues` 的序号，从 1 起，保留偏好和待核项原有占位。所有计分意见须恰好引用一次。同一单元同一根因跨版合并引用并选最直接的评分项。跨单元分别记录，异因分列。另行查出的遗漏可新增记录，填 `refs: []` 和独立的 `key`。
- 逐版依据中文、实际日文及必要上下文判断。即使本轮没有报告，也要查证上次的问题是否仍存在。填 L、M、S 表示仍有偏差，填 `-` 表示经核实该版没有此偏差。每版都给出本段连续日文证据，只有 A4 实际漏译可留空。无法判断时保留问号，单列待核，只交历史分。
- `reason` 写明中文原意、各版本偏差及变化依据。若审阅者对同一句有分歧，说明同一标准下的裁决理由。文句未改时，只有能定位的上下文变化足以消除问题，才判修复。若原意见误判，对各版一致排除。真正影响法义或查出新的必改项时，返回原文裁决和改稿流程。

## 阅读结果

`historical` 保存当轮计分，`paired` 仅在提供完整台账后才按同一手册另算。分别展示 A、R、T、十二项 `items` 和按准确性、可读性分列的 `counts`。计数指各项目受影响的单元数之和，同项目同单元只取最高严重度。分数相同仍可能有不同的偏差数。保留 `provisional` 暂定标志。表达偏好、待确认、纯表记和读者体验不加入偏差总数。

`cases` 补入原文和各版状态。首版已报告为“基线”，回查发现当时已有为“基线追认”。前版无、本版有为“新增”，前版已有而本版才首次报告为“新发现”，前后持续为“遗留”，前有后无为“已修复”。本轮报告经同口径核查不成立时可查“复核排除”。`references` 保留各版原始计分意见，方便回查。跨版结论只覆盖已逐条核实的记录。

## 离线审阅页

将脚本目录放入 `PYTHONPATH`。按下例使用审阅过的 JSON。HTML 无需联网，默认折叠各条记录，搜索可匹配段号、引句、状态和处理理由。打印会展开全部记录，退出打印后恢复筛选。

```python
from pathlib import Path
import json
from history_report import render

result = json.loads(Path("history.json").read_text(encoding="utf-8"))
notes = json.loads(Path("notes.json").read_text(encoding="utf-8"))
Path("多版对照.html").write_text(render(result, notes), encoding="utf-8")
```

仅需评分和台账时调用 `render(result)`。可选的 `notes` 含标题 `title`、导读 `intro`、待审提示字符串数组 `caveats`，以及以下两组记录。只填写已核实的引句及实际收到的反馈。

- `edits` 每项包含段号 `id`、中文 `zh`、取舍依据 `reason`，各版日文摘录直接以实际版号为键，例如 `v2`、`v3`、`v4`。
- `recall` 每项包含段号 `id`、复述题 `question`、普通读者的 `sakana`、佛法学习者的 `gpt-dharma` 和对照中文的核查意见 `decision`。未收到的回复不填，另在提示中说明缺项。
