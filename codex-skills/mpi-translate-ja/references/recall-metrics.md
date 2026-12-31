# 两版同题的分组复核

先按[开放式复述](recall.md)分别完成两版的正式盲读与逐维度核验。用相同题单、段号、顺序和判据比较。若一版缺题或另有新题，用 `reader_outcomes.py --compare-with` 分列首次验证，不能把没有旧答的题并入两版差值。

在看回答之前固定分组，保存为 `groups.json`。每个组名对应一组原段号，组内按题单顺序排列。每题必须归入且仅归入一组。下面示例适合两版都已有十题的情况，原七题与后来补入的三题沿用各自的题号。

```json
{
  "original": ["P026", "P049", "P067", "P072", "P079", "P081", "P083"],
  "added": ["P052", "P069", "P074"]
}
```

从项目根目录运行。下例读取 `v7b` 与 `v8`，换用实际完成复核的版本号。脚本只在本地读取已有回执、问题和裁决。

```sh
python3 codex-skills/mpi-translate-ja/scripts/recall_metrics.py "$ROOT" v7b v8 --groups "$ROOT/groups.json"
```

也可在 Python 中调用 `recall_metrics.build(before, after, groups)`，前两项均由 `reader_outcomes.check_outcomes(root, version)` 生成。输出为可保存的 JSON。CLI 正常输出时返回 0，无法核验时返回 2。返回 0 仅代表成功计算。

- `total` 和 `groups` 中各组分别给出题数 `questions`、维度数 `dimensions`、两次计数 `before`、`after` 和后减前的 `change`。每位读者的 `readers` 计数以维度为单位，区分已理解、部分理解、误读、回答与意见矛盾及证据不足。不能把两位读者的维度数当作样本人数。
- `answers_resolved` 要求两位读者对该题所有维度都达到 `resolved`。`questions_passed` 还要求同段没有重要意见。多维度或多条重要意见都只算一道题。只要全文还有任何重要意见，即使所有题均过，顶层 `after.passed` 仍为假。
- `rows` 按原题顺序保留组别、判据、两版每维度的读者状态与判定理由，以及同段重要意见原文。`changed_dimensions` 列出发生变化的维度及读者。若复述未变而整题转为未通过，核对 `major` 的引句和理由，说明是本题误解、同段其他问题，还是担心他人误解。分组统计不覆盖原判，不改变百分制，不把另场追问当成正式答案。

## 同一答案怎样核对两次判读

应先固定原题、顺序、维度、判据和分组。两版答卷齐备后，另请隔离的核验者只看原题、判据和匿名原答。各题独立打乱顺序，同一题完全相同的回答只判一次。不得向核验者提供对应表、读者身份、版次、分数、正文、自由意见或另场追问。逐维登记能支持理解的原话、明确与判据冲突的原话、缺少的必要证据及理由。没有主动否定错误说法，不能单凭这一点判成误读。

从项目根目录使用 Python，设置脚本导入路径，沿用现有隔离审阅和回执核验。以下函数本身均不调用模型。将 `versions` 按旧版、新版顺序排列，`plan` 使用两版核对过的同一套原题判据，`seed` 使用预先固定的登记摘要字符串。

```python
from reader_outcomes import evidence, check_outcomes
from recall_metrics import blind_tasks, blind_results, audit_answers

raw = {v: evidence(root, v) for v in versions}
key, tests = blind_tasks(raw, plan["all_criteria"], seed)
# 只把 tests 交给隔离核验者。核对请求和回执后，将其原始 JSON 作为 verdict。
results = blind_results(key, tests, verdict)
formal = {v: check_outcomes(root, v) for v in versions}
audit = audit_answers(formal, results, groups)
```

回执的 `tests` 与题目同序。每个 `pid` 下的 `options` 覆盖该题全部实际代号，每个代号下覆盖全部原维度。示例仅展示一个维度。

```json
{"tests":[{"pid":"P001","options":{"A":{"时间":{"support":"朝に","counter":"","gap":"","reason":"回答明确提到早晨。"}}}}]}
```

- `support`、`counter` 各用该回答中一段连续的日文原话。没有证据时填空字符串，不能用引号、省略号或拼接代替逐字引文。`gap` 只填缺少的必要正面证据。每项均须填写 `reason`。
- 明确反证判 `misread`。没有反证且有正证时，满足全部必要条件为 `resolved`，仍缺一部分为 `partial`。没有正证也没有反证时，说明缺口并记 `untested`。引文比对只能验证出处，仍须读原答核实理由。原答与自由意见冲突的 `contradicted` 只在正式复核判定。
- `counts` 分版列出匿名原答全维达标题数 `blind_resolved`、正式核验全维达标题数 `answers_resolved` 和同段无重要意见的最终通过题数 `passed`。`disagreements` 列出原判与匿名覆判分歧，`regressions` 列出各口径由达标转未达标的维度。遇到整题 `lost_pass` 时，逐项回看 `checks` 中两版的原答、引文、理由和同段 `major`，说明回答确有差异、判读门槛变化还是重要意见影响。无法确认时保留争议，不选较高者替换原判。
- 原题复述、自拟新情境、给定情境分别登记和统计。原题要求举出具体行动时，允许使用文中已有示例，除非原判据明确要求新例。未主动举例、在提示后会举例、能在给定场景中应用是不同结果。词义、涵盖范围、列举作用也要按各自证据判断。另场结果不得补入原题；原题中未问的跨段风险，须另读相关段落后检验。
