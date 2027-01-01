# 分步执行与复核

从 MPI 项目根目录运行。使用 Python 3.11+、python-docx 1.2、支持独立只读会话的 Codex CLI 和随包提供的 T1-Codex 语义拆分校验器。工作目录放在私有输出区，每项任务一个目录。不提交原稿、译稿、内部报告、请求正文及凭据。

## 开始前

新译默认 C＋OMP＋DeepSeek。先执行 `"$PY" "$S/omp_ja.py"` 检查 Oh My Pi，缺少时加 --install。已有版本只检查所需能力，不替换。缺少时按操作系统和架构下载官方最新稳定版并验证发布摘要，放在用户目录 .mpi-ja/bin。所有 GPT 角色由 Codex 直接调用本次选定的模型，初译与润色各用独立会话。OMP 仅用于 DeepSeek，无需在 OMP 登录或授权 OpenAI，也不要向 OMP 提供 OpenAI 密钥。GPT 型号和 OMP 版本不限，按所需功能检查。--offline 只限制辅助服务，DeepSeek 推理仍联网。不要传入英文或非本次资料，除非其用途和范围已单独确认。

MODEL 使用本次 Codex 的实际模型 ID（不加提供方前缀），EFFORT 使用本次支持的推理强度。模型不符、缺权限或会话未隔离则停止，不自动回退。初译和对照润色分别保存在 codex/draft、codex/polish，逐段校验段号、文本和注音后送审。保留两个会话及输入输出摘要。不得混用旧版证据。若旧任务要求 OMP 调用 GPT，保留记录并暂停，不在 OMP 登录。仍需两份全文回译、独立审校、评分、核销及两类盲读。

先按[三种模式](modes.md)确定用途。新任务运行 `prepare.py --output-mode work` 时默认 `--mode standard`，可选 `focused` 或 `research`。选项记录在 `work/mode.json`，不授予外发权限。续跑时省略该选项，旧任务保留原题及原有验收方式。

按 [prepare.md](prepare.md) 准备 `inputs/` 和 `work/selection.json`。优先用已确认的人工审定版本。英文参考须有匹配的哈希和审定范围，局部审定的文件用明确段号限定范围；缺失或版本不符时不附英文继续中文流程。新任务需单独取得实际授权。勿将本例的服务、上限或试译范围默认套用。

`authorization.json` 是本次授权的记录，不能用脚本生成代替用户许可。DeepSeek 和 Sakana 由 credentials_ja.lookup 按顺序取用相应环境变量（DEEPSEEK_API_KEY、SAKANA_API_KEY）、日译专用系统凭据（mpi-ja-deepseek、mpi-ja-sakana），最后才查询旧版 macOS 钥匙串 mpi-deepseek-review 或个人 MPI 凭据目录下的 sakana-api-key.txt。不得显示凭据。DeepSeek 在隔离的 OMP 进程内调用，Sakana 直连。两家分别按授权上限计数，包括失败、分批、重试。仅本地模拟测试无需凭据。

以下为 Bash 或 Zsh 命令。用当前真实工作目录、模型、推理强度及材料类型设置变量，令 PY 指向可用的 Python。所有命令按顺序检查结果再继续。对较长的书分章建立选定范围，按同一项目汇总术语、目录与授权。不要为绕过额度复制任务目录。

```sh
S=codex-skills/mpi-translate-ja/scripts
export PYTHONPATH="$PWD/$S"
umask 077
"$PY" "$S/stages.py" "$ROOT" analysis
"$PY" "$S/stages.py" "$ROOT" explain
"$PY" "$S/stages.py" "$ROOT" challenge
```

检查全部非空编号和高风险条目逐项对应、证据原句可定位、解释没有擅增语义。复核明确替换的用修订后的约束，未解决项先交裁决。原始结果保存在 calls 下的编号目录。若独立复核已确认原义，但引句抄错一处列举标点或并列连词，编辑须对照原文核实引句、解释和复核约束。仅在不改变原意时，可用 work/quote-locations.json 按段号注明原句唯一短引 exact、依据 reason 及原文和两份记录的 review_sha256（对 [原段文本, 解释行, 复核行] 用 official.encode 后计算）。只校正定位，保留原回执。实质疑义不得按抄录处理。无高风险项略过解释与解释复核。

## 拆分和翻译

```sh
run_mpi_ja_phase() {
  local phase="$1"
  shift
  "$PY" "$S/workflow.py" "$ROOT" "$phase" --model "$MODEL" --effort "$EFFORT" --genre "$GENRE" --audience "$AUDIENCE" "$@"
}
run_mpi_ja_phase split # 有匹配的已审英文时追加 --english "$EN_DOCX"
"$PY" "$S/stages.py" "$ROOT" segment-review
run_mpi_ja_phase close
run_mpi_ja_phase draft --version v1
```

Codex 按语义边界组合原文的连续子句，不改变字词。`｜` 是可读拆分提示。检查语言角色、引用边界及英文对应，若编号输出有误，用证据记录定位修复，保留原始输出，再调用 semantics.materialize 生成拆分与校验文件。拆分复核只发原中文、相关术语、中文约束和改动项。用原 T1-Codex 校验器分别核查 draft 和 review 两阶段，真实会话标识及原文哈希必须匹配。

首稿在 versions/v1/target.json，核对每个段落的完整性、标题和注音。跨段首次出现、同形词、多读音及未收录项依据语境确认。模型提名的注音仅供挑选，可将校正后的全词列表传给 workflow.assemble，保留命中依据与排除原因。未经确认的读音不输出，列入待审。如果目录的译名与正文不同，先逐项核对同义标题和编号。

## 独立审校与裁决

```sh
run_mpi_ja_phase review --version v1
run_mpi_ja_phase compare --version v1
"$PY" "$S/finish.py" "$ROOT" v1 score
```

review 同时运行两个新会话的日译中、独立中日审译和 Codex 审阅。回译及盲读与原文完全隔离，审译不看回译。独立评分者只看原文按编号分出的单元以及本版日文、术语。不同任务的输出必须分别核对覆盖、引文、实际模型、哈希和会话。compare 需要两份回译及两位审阅者完成，另开会话以中文原文和实际日文裁决。核对 [scoring.md](scoring.md) 规定的根因、分类、计数和证据，人工或本地裁决者不得用修改哈希代替真实复核。

如有明确误判、漏项或上轮待核，放在版本目录的 decisions.json。字段为 target_sha256、adjudications 和 closed。修改已有发现的记录含 index（从 1 开始）、original（原对象）、replacement（同格式）和 reason；新增项含 addition 和 reason。closed 每项列出上轮 root 与对应新版证据 evidence。resolutions 按原段号或意见来源和序号（如 P052、双语:1、评分:2）记录经核验仍可保留的具体原文依据。实际需要改文的意见留在旧版，改好后逐条核实新版证据。不得以笼统结论解除待核项。覆盖不全须补审。确实未改文时，完成独立复核并记录 unchanged_evidence，不能仅凭初稿分数开放阅读。

评分结果绑定审校记录和裁决。修改裁决或修复审校记录后须从受影响的版本起重新计分。不得修改原始模型返回值。

实质修订保留旧稿，在 versions/v2/target.json 另存按同样顺序修改的稿件。只修改 ja 与 ruby，记录修订痕迹。用新版目录的 revision-record.json 保存每处修改记录，数组各项含 id、prior、change 和 reason，审校报告将逐段列出修改理由。v2 及以后各轮均指定实际前一版。

```sh
run_mpi_ja_phase review --version v2 --previous v1
run_mpi_ja_phase compare --version v2 --previous v1
"$PY" "$S/finish.py" "$ROOT" v2 score --previous v1
```

改动段连同相邻段重做双回译，未变的段落必须逐字核对后沿用先前结论。中日审译及评分仍覆盖全文。如改动会影响更远语境，扩大复查范围。双语复核后总分至少 80、准确性至少 40，全文已审、资料完整、必改及重要待决项均已解决才可进入盲读。双读者各自独立读同版全文。对应意见按原次序记录在 reader-decisions.json，含 target_sha256，以及 sakana 和 gpt-dharma 两个数组，每项含 id、decision、reason。保留原译填 retain 并列明依据。需修改时创建下一版本，再次执行回译、复核及必要的盲读。

## 全文盲读和关键题

完成必要的双语复核后再盲读。只用实际存在的版本。若首稿经复核无须改文，记录具体依据并用 v1。按[开放式复述](recall.md)把题目写入 `work/recall.json`，判据另存。两位读者在同一次全文盲读中各自答题。

```sh
version=v2
run_mpi_ja_phase read --version "$version"
J="$ROOT/versions/$version/reader-judgments.json"
test -e "$J" || "$PY" "$S/reader_outcomes.py" "$ROOT" "$version" --template > "$J"
# 依据预先确定的判据核对两份原答，填写 J 及 reader-decisions.json 后再运行
"$PY" "$S/reader_outcomes.py" "$ROOT" "$version" --require-pass
```

新任务的 reviewed 导出核验准确性 50、非暂评、两组关键题和全文重要意见。可读性 48 为改进目标。未完整通过时导出 work，不能用追问回填原答。最多两轮集中修订，轻微偏好不触发改稿。首稿无需实质修订时，下面的版本列表只传 v1，回译底稿照常导出，不生成空的修订记录。

## 交付与异常

```sh
"$PY" "$S/finish.py" "$ROOT" v2 reviewed
"$PY" "$S/review_copies.py" "$ROOT" v1 v2
"$PY" "$S/semantic_report.py" "$ROOT" "$ROOT/交付/中文语义分析与拆分.docx"
"$PY" "$S/differences.py" "$ROOT/versions/v1/differences.json" "$ROOT/versions/v2/differences.json" --out "$ROOT/交付/双模型回译差异.html"
"$PY" "$S/audit_report.py" "$ROOT" v1 v2 --out "$ROOT/交付/审校报告.html"
```

以上版号及目录替换为实际值。review_copies.py 生成带原生批注的 work/修订工作记录.docx 和两份按段列明版本的中文回译底稿。批注本供内部核查，阅读版不附批注。按 [word.md](word.md) 校对成品。本地核实全部材料后填写 work/conclusion.json，含 status、pending（待审事项数组）、comparison（旧稿对比数组）、layout、note，禁止省略尚未完成的验证。无旧稿时注明未比较。报告中明确实际页数、渲染器和验收范围。保留审校记录，不打包原始凭据与请求正文。

超出额度时禁止转借。相同请求复用已完成的有效结果；确定失败并获准重试后对原命令附加 --retry。review/read 的 --only 可指定缺失的角色（back、gpt-back、bilingual、score 或 general、dharma）。已登记 reserved 的请求先查进程及响应，无证据不能标成功。中断不回退计数，也不自动为同一角色另开付费请求。遇到未完成的审校只能运行 finish.py 的 work 模式生成内部预览，列明缺项。交付未完成稿须先按 SKILL.md 取得本次明确同意。

## 已有译稿的下一轮

用[匿名逐句择优](choices.md)记录取舍并另存新版。审校前先计算改动及上下文范围。仅在外部服务的新额度已明确获准后，才可在原授权旁记录 `extension-提供商名.json`。保留原文件和既有计数。追加记录的 `base_sha256` 为 `sha(encode(load(root / "authorization.json")))`，`provider` 与原提供商相同，`extra` 为获准新增次数，`approval` 记录用户许可依据及限制，`requests` 将允许的角色映射到核准请求的 `sha(payload_for(role, prompt))`。这些函数来自 official.py。请求正文变化须重新核对授权，余量不可转作其他任务。不要借改授权文件或重建目录避开累计上限。

在 read 前准备[开放式复述](recall.md)，在双读者完成后逐题记录实际理解。按[多版同口径复核](history.md)核实各轮分差。新版交付时，finish.py 的 reviewed 或 work 以及 review_copies.py 都可传 `--out "$ROOT/第四版"` 另存。将该版的结论存在 `versions/版号/conclusion.json`，避免复用旧稿结论。核对原版交付及摘要没有变化。

## 多轮修订的分次授权

保留历史授权及原始回执。若已有增量授权，另获新的独立限额时，在 `revision-grants/<本轮授权编号>/grant.json` 写入原授权的 `base_sha256`、明确范围和许可记录 `approval`、各服务独立的 `limits`。对每一版生成 `requests-<版号>.json`，含 `grant_sha256`、`target_sha256`、`requests`。授权摘要均用 official.py 的 `sha(encode(...))`，日文摘要取 `scoring.make_scope`。按允许的角色核对 `post_prompt` 最后一行的有效载荷，再用 `sha(payload_for(role, prompt))` 绑定对应请求。回译只选 `changed_window`，完整中日审译仅附本篇适用术语，普通读者仅收可见日文和中立问题。重复授权或角色与摘要不匹配时暂停外调。

同一授权下的改稿只追加绑定文件，失败和重试共享本轮对应服务上限。新授权不能借用旧授权的余额。调用记录仍按服务连续编号，原回执不重写。历史审批与当前许可范围、版本及请求摘要要逐一核实。授权记录和待核金标准均保留在本地。

## 独立安装与 Windows

在安装入口标明的根目录运行。用入口指定的虚拟环境 Python 加 `-X utf8 -B`。随包提供 T1-Codex 校验器，手册与术语表路径见入口。运行 `scripts/check_install.py` 只检查本地资料及 CLI 参数。需要补充密钥时运行 `scripts/credentials_ja.py --configure`，由成员在本机系统密码框输入。已存在的环境变量优先，其次为日译专用系统凭据，再按原有路径查找。允许个人申请与项目组提供的密钥混用。取消时保留已完成的配置，不代表服务已验证。密钥不可写入聊天、参数或工作记录。

以下示例供 PowerShell 使用。先用入口中的实际绝对路径设置 $PY、$SK 和 $ROOT。任务目录位于当前用户的私人工作区。正文中的 Bash 示例在 Windows 上用参数数组执行，省略 umask，不要把带空格的路径拼成一条命令。

```powershell
$S = Join-Path $SK 'scripts'
$env:PYTHONUTF8 = '1'
& $PY -X utf8 -B (Join-Path $S 'check_install.py')
if ($LASTEXITCODE -ne 0) { throw '日译环境检查失败' }
```

安装自检只使用模拟样例。缺少必要授权时只准备本地材料。服务、独立会话或证据缺失时说明停在哪一步，不能降低审校标准。
