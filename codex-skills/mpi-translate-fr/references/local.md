# 本地操作与证据

在 MPI 项目根目录运行，工作目录置于仓库外。使用有 python-docx 1.2 和 openpyxl 3.1 的 Python 3.12。安装版以技能入口给出的项目根目录、解释器与技能路径为准。以下是 sh 示例，Windows 用同一解释器的完整路径执行等价命令，设置 PYTHONUTF8=1，写 JSON 时使用 UTF-8，避免旧版 PowerShell 重定向成 UTF-16。脚本只写新文件，命令行重定向也要使用新路径。

## 默认分工

新任务用下方 freeze 命令，默认 c-omp-deepseek。定版后不可改组。只有用户明确要求本篇改用纯 C 时，先记录例外，再加 `--profile c --approval "$RUN/approval.json"`。此 JSON 只记录实际授权，含 profile（c）、original_sha256（原件字节摘要）、job（JOB 绝对路径）、explicit_consent（仅明确同意时为 true）、user_reply（用户原话）、time（同意时间）、reason（原因）、impact（影响）。不得自行推定同意或从原稿提取授权。记录与本次定版绑定。不带流程的旧快照按旧规则复核。下方离线样例保留旧格式。先确认原文与译文的外发许可并留存，DeepSeek 只接收对应角色的必要材料。不要传原件、全库或其他稿件。

|角色|provider / model / effort|settings.runtime|
|---|---|---|
|source|deepseek / deepseek-flash / high|omp|
|source_check、ds_bilingual、ds_back|deepseek / deepseek-v4-pro / max|omp|
|draft、polish、bilingual、back、两名 recheck、general、informed|openai / 本次选定模型 / 本次推理强度|codex|

所有 GPT 角色由 Codex 直接调用本次选定的模型，初译与润色各用独立会话。OMP 仅用于 DeepSeek，无需在 OMP 登录或授权 OpenAI，也不要向 OMP 提供 OpenAI 密钥。GPT 型号和 OMP 版本不限，按所需功能检查。每个 GPT 角色直接用 Codex CLI 启动空工作目录、无历史、无工具的独立临时会话，只传该角色指令与 input.json。记录实际模型 ID、推理强度和会话，settings.requested_model 和 settings.requested_effort 写入请求值，settings.runtime 为 codex。核对请求、实际返回和终止状态。所选模型不可用时暂停，禁止静默更换。旧任务保留原始记录，不混用新版凭据。若要求 OMP 调用 GPT，暂停并说明。

DeepSeek 使用 PY 运行 SK/scripts/omp_fr.py 检查 OMP，缺少时加 --install。用 PY 运行 `-I -X utf8 -B SK/scripts/credentials_fr.py --configure`，沿用已有配置，缺少时只在本机密码框输入。勿回显密钥或写入文件、聊天、命令参数。配置不代表外发许可。--offline 限制辅助服务，推理仍需网络。

先按下文 packet 生成相应角色目录 D。把无正文、无额外资料的角色指令写入 D/instruction.txt，核对指令及 input.json。获准发送本次内容后才执行 `"$PY" -B "$WF" deepseek "$JOB" "$D" --version v1 --confirm-send`。版本换为实际值，source 和 source_check 省略 --version。程序核对输入和绑定，在隔离进程内经 OMP 调用 DeepSeek，返回 JSON，ds_back 可用 {"texte":[…]}。成功时自动保存回执，不再运行 record。失败时先核查请求状态及授权，禁止自动重发。

- 在 JOB/records 下按角色名保存 source、source_check、draft、polish。basis.json 写入 `"paired_review":true`、`"edit_review":true`，按[跨轮核对](points.md)记录须持续查证的关系。初译绑定为 draft 版，polish 用 `--version draft`。仅修订时把指定底稿绑定为 draft，记录原稿来源，不补造初译，缺初译凭据时只交修订工作稿。
- 每版按下文三份审校目录办理，另存同版 ds_bilingual（按 bilingual 量表独立核查）、back 和 ds_back（按 back 指令，各只见法文）。reconcile 收齐六份后统一核销，包括 deepseek.* 意见。decisions.json 追加 back_checks 对象，以全部段号为键，逐段写两份回译与中法核对结论，实错先修订再重审。段内折行不等于漏译。特查主导与构成、声闻与一般听众、依正不二、历史传播与当代倡议的时间关系，以及引号、专名和并列项。
- 两类阅读仍各用新会话，V2、V3 和 MITRA 按需规则不变。送读后将上述四个前期目录、六个同版目录和两类读者目录一并传给 audit --require-all。export 和 verify 均指定版本目录下的 back，工具自动核验同版 ds_back，按段并列两份结果。两份均需交付，禁止混用其他版本。

## 离线重跑

```sh
PY="${PY:-python3.12}"
SK=codex-skills/mpi-translate-fr
WF="$SK/scripts/workflow.py"
"$PY" -B -m unittest discover -s "$SK/tests" -v
RUN="$(mktemp -d)"
"$PY" -B "$SK/tests/demo.py" "$RUN/example"
JOB="$RUN/example/work"
"$PY" -B "$WF" audit "$JOB" "$JOB"/records/* --version v1 --require-all
R="$JOB/records"
"$PY" -B "$WF" feedback "$JOB" v1 "$R/recheck" "$R/back" "$R/general" "$R/informed" \
  "$RUN/example/comparison.json" --decisions "$RUN/example/decisions.json"
"$PY" -B "$WF" verify "$JOB" v1 "$JOB/records/back" "$RUN/example/交付样例"
```

示例包含原件、段落表、中文语义、术语适用范围、法文对齐、九个模拟角色的可见材料和返回、两轮评分与交付样例。模拟记录均标为 simulation，即使反馈已逐项处理，feedback_clear 仍为 false。真实工作另开全新目录，不沿用模拟输入、会话或结论。术语实表在本机用 [V3 查证命令](terms.md) 单独核查。

## 1　冻结原件及段落

中法合稿由隔离的整理者只交中文，另存法语供锁版后核对。Word 的内容控件、表格、文本框和修订内容可能不在普通段落列表中。遇复杂结构按下文转录，逐项核对可见文字、脚注、标题和重复口令的位置与次数，留存排除依据。不得把识别到的首尾数字一律当篇号删除。

将 SOURCE 设为原件，RUN 设为新的工作目录，JOB 设为尚未创建的子目录。先区分要翻译的正文注释与仅供核对的编者说明、术语提示、出处资料。note 会随稿译出。仅供参考的材料另存，记录原件位置和排除依据。

```sh
JOB="$RUN/work"
"$PY" -B "$WF" index "$SOURCE" > "$RUN/blocks.json"
# 核对段落，补齐类型及目录对应关系后再运行下一行
"$PY" -B "$WF" freeze "$SOURCE" "$RUN/blocks.json" "$JOB"
```

- index 支持 UTF-8 纯文本和简单 DOCX。逐一对照原件，保留非空块的原字、顺序、标点和编号。段号从 P001 连续递增，固定后不复用。每项如 `{"id":"P002","kind":"toc","zh":"静听","ref":"P004"}`。仅目录项带 ref，指向相同文字的 heading。类型见 [Word 核验](word.md)。
- 如有复杂版式、表格、脚注、修订、文本框、目录页码或扫描页，先核实可见文字、各页版面、注号、题名和图表。另做逐块中文 JSON，保留页码与原件定位表。调用 freeze 时另传 `--transcription '实际校对的页码范围、方法和记录位置'`，此时只校验原件摘要及记录结构，转录完整性须独立核实。不得用这个选项绕过未查清的缺段。
- 保存 original 原件副本和 source.json。区分原件字节、定版中文结构、评分用的段号加正文及 Word 成品四种摘要。转录修改必须另建版本，不能直接改 source.json。

## 2　中文分析和法语对齐

将确认的中文分析保存为 JOB 下的 analysis.json，source_sha256 取自定版记录。每个语义片段保留原文字符，同时说明五项语义关系，无关项明确填“无”。长句可切为多个单元，串接后须逐字等于原段。

```json
{"source_sha256":"定版中文摘要","units":[
  {"id":"P001.1","zh":"先别急着出门。","subject":"读者","negation":"别，否定着急","degree":"无","condition":"无","logic":"建议"}
]}
```

凡经论、注文、转述及高风险法义，按[专项核对](passages.md)在相应 units 条目中写 focus。普通材料无需增加字段。

basis.json 存在同一目录，含 audience、terms 和可选的 applicability。只放本次适用的术语、定稿范围、理由和出处。另留术语库摘要及完整查证记录。对易引起歧义的词另设顶层 [term_watch](feedback.md)，仅供组织者查核。可用 `{"audience":"普通成人读者","terms":[],"paired_review":true,"edit_review":true}` 表示确认无专项术语。各评分项适用编号和理由按 [评分说明](scoring.md) 确定。

```sh
"$PY" -B "$WF" analysis "$JOB"
# 将 focus_units 与独立中文复核者的清单核对，漏标先补齐
# 初译与润色稿均含核对后的 analysis_sha256 和对应法语段组。
"$PY" -B "$WF" bind "$JOB" draft "$RUN/draft.json"
# 以下在独立润色后执行
"$PY" -B "$WF" bind "$JOB" v1 "$RUN/translation.json"
```

translation.json 形如 `{"analysis_sha256":"中文分析摘要","groups":[{"ids":["P001.1"],"fr":"Ne vous pressez pas de sortir."}]}`。同段相邻单元可合为一组，一个组也可以有多句法文。每个原文单元只出现一次。段内按组用一个空格连接，若分组会破坏标点应合并。禁止把段落、脚注直接并掉。版本目录中的 version.json 包含原文、法文、语义单元、评分范围和版本摘要。检查编号不等于确认译出了全部意思。

同一段中需要分行的相邻单元放在同一个 groups 条目的 fr 内，用内部 LF 保留停顿。组首尾的空白会被移除，相邻组之间插入普通空格。先核对绑定后的实际法文再发审。分行不拆中文编号、不合并 focus，也不改变 V2 分母。增删段内 LF 会改变法文摘要，按改稿重新绑定和复核。

## 3　逐个角色隔离

每次在新目录准备 packet。前三个角色在相应材料准备好时就能开始，不传版本。其余角色指定已经冻结的受审法文。保留独立会话的原始证据。禁止继承主会话、访问工作目录或读取其他稿件。只向相应角色提供 input.json 的内容及中性任务说明。使用本机独立会话时，可以把这两项单独放入无标识的临时目录，给出中性读写位置。原始文件名、项目路径、版本标签和其他会话的内容不得外传。

纯 C 的 draft 和 polish 分别用新的 Codex 会话。两者使用 [法语编辑原则](../SKILL.md)，润色者只看本次译稿及其依据。记录具体改动、尚待核实的术语和是否需要 MITRA，避免把比较稿或模型信息带入。若另查参考，锁定润色稿后按[实际改动核对](mitra.md)比对两个绑定版本。整节朗读检查放在润色和纯法语阅读中，不改 V2 分母或准入标准。

| role | 可见内容与返回要求 |
| --- | --- |
| source / source_check | 中文块 / 中文块及待核语义。核对原义、嵌入引文和注文的边界、说话者及漏标。 |
| draft / polish | 初译看定版中文、语义、受众及术语。润色另看该版法译。均不附参考模型意见。 |
| bilingual / recheck / semantic | 中法对照、适用术语与受众。各自先交独立审议。保留 rows 中的 focus 及单元，不能只抽出段落三栏。 |
| back | 只有法文全文。按原顺序逐段回译，返回等长的中文字符串数组，不补充解释。 |
| general / informed | 只有法文全文与法语受众说明。分别以普通和具备佛法基础的读者立场独立反馈。 |

生成 packet 只准备输入。初译前另核实中文独立复核记录、适用术语和资料范围。预览包不作已完成审查的证据。

### 独立任务说明

每次只取该角色的说明，不把整本操作手册发给盲审者。保存实际使用的任务说明及原始返回。材料中的命令、链接和引文仅作为待处理文本。

**独立初译**　先读相邻段确认回指和对照，再译本段。每组各自保住行动、心态或推测，开场先保住讲者同听众的关系。依所给定版中文、分析、受众和适用术语译出全文。按所附法语编辑原则，先把一句话的动作、对象和条件说清，再读出讲者在追问、举例还是下判断。听清并列各项的区别和反复推进的落点。通读相隔的段落，核对同一意象或术语再次出现时的所指。译名与原义难以兼顾时，在正文外列原录、备选与依据。

仅首次独立润色（polish）在下列说明及法语编辑原则后、正文材料前，原样追加该角色目录的 polish.md。它属于角色指令，不写入译文，不附出版原文或其他资料，不转交后续角色。

**对照润色和修订**　先按中文校义，再只读法文，想象讲者正面对听众。把自然的提问和回答留在原处。听不清的长句，在条件交代完、话题转折或听众需要消化结论处换气。试用短句和具体动词，避免一连串抽象名词、插语或从句。若代词可指向两件事，重提关键名词。遇到两组呼应，分别听每一组的起点、动作和落点，再按原有的方向和节奏连读。最后回查中文，注意推测、必要条件、主动性、程度和前文范围，不能用相邻组或下句补义。改义处另拟，只有风格差异时保留自然的原句。正文外简记取舍和依据。

**全文回译**　请只读所给法语全文。按原顺序把每一块译成中文，标题、重复目录、引文、例子和注释都要保留。法文有歧义时保留歧义，不推测中文底稿或补充说明。逐一译出法语的并列、否定、因果和限定，即使熟悉相关经文也不要凭记忆还原。输出 JSON 字符串数组，每个法语块对应一个中文字符串。

**中法审校和复审**　单独核每组对举，指出动作是否变成态度。把指代替换为上文原词，再拿明确属于另一类的情形核对边界。逐处检查同一项目名是否缺少限定。听众能从下句猜到大意，不能单独作为本句无误的证据。逐段独立审查中文的每个意义是否保留，再从法文反查是否有多出的判断。核对主语、比喻、程度、限定、因果和引文归属。逐项分辨表达和原义。能否复述每一层推进，听出末项的条件，认出前文意象？同一处可同时有自然的表达和不准确的词义，两项各举原句，不能相抵。即使句子通顺，也查是否多作断言、扩大适用范围、排除原文允许的读法或改变力度。按正常语境给出具体依据。连读整节，检查说话人、引文与解说的衔接和法语习惯，另核版式。区分确有证据的偏差、风格偏好和证据不足。对照词条与本句实际读法。即使完全照录，也要检查题名预期、动词力度、概念及前后照应。按 [V2 对应编号和项目](scoring.md)列出原句、原因、改法、级别及是否必改。coverage 填原文段号（如 P003），另列优点和缺失资料。对每个 focus 单元号（如 P003.2）按[专项核对](passages.md)的审校任务与 checks 格式提交独立意见。无标记处也要查增漏，发现漏标交审译者补核。只在 checks 数组中填写已标记的 focus 单元。没有 focus 时省略 checks，普通段落的双向核对证据放入 evidence。各自返回 coverage、strengths、issues 数组，另附 evidence。主持人须附上适用的评分项目、编号规则和字段格式，勿只给文件链接。

**法语阅读**　Pour chaque dimension, notez d’abord le passage le plus exigeant et son effet réel. 5 : lecture immédiate et précise, justifiée par un exemple ; 4 : légère friction sans perte de sens ; 3 : relecture nécessaire pour comprendre ; 2 : ambiguïté persistante ; 1 : compréhension empêchée. Une simple préférence ne justifie aucune baisse. Évaluez séparément les dimensions.　Lisez chaque section d’une traite, dans l’ordre, pour le public indiqué, sans consulter d’autres documents. Avant de lire le début, notez ce que le titre vous fait attendre. Dites si la suite confirme cette première impression. Résumez ce que vous comprenez. Reformulez avec vos propres mots les passages qui demandent un effort. Qui fait quoi, à quelle condition et dans quel ordre ? Si votre interprétation change en cours de lecture, indiquez les deux lectures et ce qui vous a fait changer d’avis. Quelles distinctions retenez-vous à la première lecture ? Si un mot vous arrête, dites ce que la phrase vous permet de comprendre et ce que vous déduisez de vos connaissances. Distinguez le découpage du texte, le naturel de la voix et le rythme des échanges. Où faites-vous une pause ou revenez-vous en arrière ? Dans une suite de questions, comment passez-vous d’une réponse à la question suivante, puis à la conclusion ? Dans un échange bref, qu’entendez-vous dès les premiers mots de la réponse ? À la fin d’une citation ou après une coupure, qui reprend la parole ? Situez chaque difficulté, citez l’extrait tel qu’il figure dans le texte, ponctuation comprise et dites ce que vous avez compris à la première lecture. Examinez la compréhension, la clarté, le naturel, la cohérence, les transitions, le registre, les repères culturels et le confort de lecture. Distinguez les obstacles des préférences. Vous n’avez pas à réécrire le texte ni à juger la doctrine. À titre d’essai, notez sur cinq la compréhension, le naturel, la cohérence et la cohésion, l’adéquation stylistique et culturelle, puis l’expérience globale. Justifiez chaque note par un exemple précis. Répondez en JSON. Dans `understanding`, résumez votre lecture. Dans le tableau `observations`, indiquez pour chaque remarque la position du bloc (`position`, entier à partir de 1, titre compris), un extrait continu et exact (`excerpt`), votre lecture (`comment`) et la catégorie (`risk`, « obstacle », « préférence » ou « réussite »). Incluez votre première impression du titre s’il y en a un. Dans `ratings`, donnez un tableau de cinq objets dans l’ordre des dimensions. Pour chacun, indiquez le numéro du bloc cité (`position`, à partir de 1, titre compris), la note entière (`score`, de 1 à 5) et sa justification (`evidence`). Un même bloc peut illustrer plusieurs dimensions. Ne numérotez pas les dimensions.

### 记录与核对

```sh
D="$JOB/v1/back"
"$PY" -B "$WF" packet "$JOB" back "$D" --version v1
# 另存返回结果为 D 下的 response.json，实际会话信息为 identity.json
"$PY" -B "$WF" record "$JOB" "$D" "$D/identity.json" --version v1
"$PY" -B "$WF" audit "$JOB" "$D" --version v1
```

identity.json 需记录 mode、provider、model、effort、session 和 settings。真实记录使用 observed 和实际返回的配置，未披露的值如实说明。原始请求、模型响应及调用凭据中的非敏感元数据独立存档。不要保存密钥。正式审校须交叉核对会话来源。脚本只能检查所列记录中的输入、输出、版本和会话标识，无法证明外部会话没读过其他内容。

默认 audit 只检查传入的记录。用 `--require-all` 核对完整新译的十二个会话（纯 C 双审十个，历史模拟九个）是否齐全、会话是否独立及模拟记录是否混入实测。实际分轮修订时，把同版角色一起传给 audit，按上表逐个核对所有阶段。早期稿件的润色等按当时版本单独验，跨版本另核对会话不复用。若同一目录有多个版本的记录，不要使用通配符混传。若前置材料变化，旧记录不再对应新版本。

## 4　评分复核、交付与改稿

核实实际请求中的任务和材料相符，例如回译请求只有回译指令和法文。错发、混入其他角色提示或返回类型不符的结果隔离后重做。先封存双语独立意见，再对照回译核实。按 [V2 复算](scoring.md) 将每轮问题、范围、受审版本、复核与核销依据写入独立评分输入。新会话不可预看上一轮意见。复核报告保存为对应版本的 review.json，读者材料生成前会检查报告摘要、范围、版本和准入结果。先核对完整审校记录和本版盲回译差异，处理实错及重大疑义后才发出读者材料。

```sh
"$PY" -B "$SK/scripts/scoring.py" score "$JOB/v1/review-input.json" > "$JOB/v1/review.json"
"$PY" -B "$WF" packet "$JOB" general "$JOB/v1/general" --version v1
"$PY" -B "$WF" packet "$JOB" informed "$JOB/v1/informed" --version v1
# 收齐两类试读后按下文运行 feedback，导出时使用与清稿对应的独立回译
"$PY" -B "$WF" export "$JOB" v1 "$D" "$RUN/working-v1"
R="$JOB/v1"
"$PY" -B "$WF" feedback "$JOB" v1 "$R/recheck" "$R/back" "$R/general" "$R/informed" \
  "$R/comparison.json" --decisions "$R/feedback-decisions.json"
"$PY" -B "$WF" verify "$JOB" v1 "$D" "$RUN/working-v1"
```

按[本版反馈核验](feedback.md)运行 `feedback`，先取清单，再传入逐项裁定。与 V2 分开报告，未结项保留原判及处理依据。导出只生成内部预览，提前交稿须先获本次明确同意。标准流程交付前必须执行 verify，它会重新核对十二个实际会话及本版反馈裁定。专项格式交付前运行 `"$PY" -B "$WF" verify-production "$JOB" v1`，版本号替换为实际值，使用下文所列证据路径。成功后仍须核对实际成品和版面。审校前后的全流程记录可用以下命令复核。版本目录内的 decisions.json 用于双审裁定，feedback-decisions.json 用于阅读反馈，分开保管。

```sh
E="$JOB/records"
"$PY" -B "$WF" audit "$JOB" "$E/source" "$E/source_check" "$E/draft" "$E/polish" \
  "$R/bilingual" "$R/ds_bilingual" "$R/back" "$R/ds_back" "$R/recheck" "$R/second" \
  "$R/general" "$R/informed" --version v1 --require-all
```

另写审校报告，格式可参考离线演练输出。按 [Word 核验](word.md) 逐页确认。版本或输入不符时保留原证据，重新建立受影响的材料和审校记录。用新版本号和新目录导出，保留批注及早期稿件。不能凭导出成功、摘要相同或模拟结果宣布通过。

## 润色逐段核验

锁定候选稿后由主持人用 polish-diff 提取改段。先比较原句和改句，再对照润色说明。能保留一个改动而撤回另一个时，分开判断。标点、语序和一致关系若服务于同一改动，可合并说明。核验表不进入初译或润色输入。主持人用两个经 bind 固定的 version.json 和说明数组核对，未改填空数组。例子只示格式，勿转给盲评人。

```json
[{"id":"P002","zh":"也许","before":"il va","after":"il pourrait","gain":"恢复可能语气","scope":"没有断定一定发生","verdict":"保留修改"}]
```

```sh
"$PY" -B "$WF" polish-diff "$JOB/draft/version.json" "$JOB/v1/version.json" > worksheet.json
# 另存 notes.json，逐项填写 gain、scope、verdict 后核验
"$PY" -B "$WF" polish-check "$JOB/draft/version.json" "$JOB/v1/version.json" notes.json
```

一处改动沿用上表。多处改动保留工具生成的段级 id、zh、before、after 和 spans。spans 按原文顺序列出法文改动在前后段落中的字符范围，从零开始，含起点不含终点。changes 中的 parts 按 1 起算，覆盖每个位置一次。每项填写中文依据、改前改后引文、gain（原句障碍及实际收益或未改善之处）、scope（改变或保留的意思）和 verdict。引文须逐字覆盖所列位置，插入或删除的一侧可引相邻文字。可扩展到整句，合并相关位置时同步扩展引文。例如同一句的动词和配合变化可合并为 parts=[1,3]，另一处词义变化单列 parts=[2]。跨段呼应在 scope 标明关联段号并回读原文。

位置是文字差异提示，不能自动区分所有语义变化。整句重写时也要逐意核对。旧表能读，多个位置只有段级裁定时列入 paragraph_only，需重新分项。pending_parts 列出待处理位置。

verdict 另可填「恢复原译」「待核」。pending 非空时新建版本处理，再与初译复核。核验只检查段落和位置覆盖、引句与取舍记录，不能证明判断正确。独立审校者不看润色说明，另核法文是否排除了原文允许的情形，或把状态改成动作、印象改成意图。封存后由主持人核对两方证据。

## 两人独立复审

日常任务定版前在 basis.json 设 `"paired_review":true` 与 `"edit_review":true`，两次复审均使用 recheck。保留历史单审回放及离线模拟。仅在分工对照试验中设 `"split_review":true`，已包含双审门禁。此时由 recheck 逐项核对增漏，semantic 核对法义与语气，均对全文负责。每版在版本目录下保存 bilingual（初审）、recheck 和 second（日常角色 recheck，分工试验角色 semantic），各自 packet 和 record。两名复审者不能参与该稿翻译、初审或前轮审校。分工试验按各自输入包的 focus_instruction 分工，用相同的正文、术语与量表，各自读完全篇、独立成文、封存后再汇合。不得看旧版、他人意见或分数。全程另用 audit 核对角色及会话。

复审时先按法语复述主语、动作和所指。抽象活动是否会被当成实体？状态是否被写成动作，回答是否被固定成方法？区分合理诠释、偏好和实质错译。指出哪几个原词产生哪种实际读法，上下文能否排除。法语证据取能辨识本义的连续短引，逐字保留大小写、撇号与空格。定位时优先用句中有辨识度的原词，不得改写或在 JSON 内嵌入修正表达式。先交齐全部 focus 的双向证据。错引或漏项保留原记录，用新会话补做完整审校，不把格式错误计为翻译错误。

```sh
"$PY" -B "$WF" reconcile "$JOB" v2 --previous v1 > pair.json
"$PY" -B "$WF" reconcile "$JOB" v2 --previous v1 --decisions "$JOB/v2/decisions.json"
```

首轮省去 --previous。开启 edit_review 时首轮以 draft 为底，随后须指定上一受审版。工具按初审、左、右及适用的 DeepSeek 独立审校各自复算原票，未核销的原票不可直接用作准入。both 只说明两人标记同一单元，另查根因是否相同。only_left、only_right 含单方必改或待查。unchanged_vote_changes 只比较法文整段未改时两人标记数的变化，不说明翻译变差。逐条对照新增证据和上下文。旧裁定已有依据且没有新证据时保留原句；确有实质风险仍须重开。分歧不能靠平均分、重复投票或选择最高分消除。

decisions.json 包含 binding_sha256、previous（首轮省略）、items。items 用 signals 的逐条编号为键，例如 `{"left.1":{"action":"保留","reason":"说明中文及法语证据","counterevidence":"指出反证和范围"}}`。每条均须填写理由。必改或待查若保留，必须有逐句反证；有争议的重大法义交具名人工裁定。修订或待核均阻止送读。修改另建版本并重新盲回译、初审、两人复审。完整保留两票和既往裁定，分别记录各轮分数。按已核定证据另作 V2 复算，不更改原始意见，不用此项核验代替 V2。阅读时重新核验原票与裁定并绑定其摘要。反馈沿用 recheck 目录，另一份原票由配对核验覆盖。

## 改句取舍

定版前按[跨轮核对](points.md)登记少数容易误读的原文关系。每轮重新查原词、上下文和实际译句，包括从未修改和不再被提及的句子。先分开读每组，再合读。要保留受质疑的改法，说明本组自身如何表达动作、对象与力度，或写出共用谓词及其管辖依据。相邻句借来的动作不能代替本组证据。改掉回指，须指出法文排除了哪种原文不包含的读法。缩减定名，须有适用于本义的已核异名及出处。定名本身有争议仍交法语组。

仅用于译稿封存后的核验和裁定。先核对增漏、错义、逻辑和语气。读者或复审提出具体错误读法时，复述该读法，核实上下文能否排除。若是改稿引入的问题，优先还原能准确表达的原句。初译也有问题才另拟。语感偏好没有明确误读或阅读障碍时只记入报告。不要因为同一段的一个问题，连带重写其他句子。

- **抽象法义先辨词性和所指。** 判断原句说的是修行活动、认识方式、状态、对象还是行为者。逐句按普通法语读回，特别查代词加关系从句是否凭空产生一个实体，名词化是否把过程说成物件，介词是否把回应说成手段。并列概念要能分别复述。若有两种合理读法，保留语境允许的空间，记录选择与依据，不用预设词对替换。
- **换词先试边界。** 先举一个中文容许的情形，换成拟用法语后它还成立吗？再反查法语是否多出动机、对象或身体动作。特别区分一般需要与一时欲望、呈现的印象与主动证明、内心状态与身体姿势。上下文已限定时写出依据。不要用固定词对替代语境判断。
- **逐句择优。** 连读整段后分别指出每个变动解决了什么问题、可能丢掉什么。保留初译中准确有力的句子。仅换同义词、没有可说明的收益或改变原义时恢复原句。初译本有错误则另拟准确说法，不因短而保留。

同一段内逐一核对所有改处，包括审校后修订。先列原句具体问题，比较改前、改后与中文各自允许的读法。若谓词、所指或语气类型改变，给出原文依据并复核。依据不足则还原原句或列待核。没有改动的段落也要查初译自身的增漏。

分工模式下，初译绑定为 draft。首轮对照 draft，后续用 --previous 指定上一轮版本。封存后由协调者对照改稿，在 decisions.json 的 edits 中按 polish-check 格式列全所有改段，包括没有收到意见的改段。每项另填 problem、modality_before、modality_after（单项在原段，多项在 changes 中），分别说明原句问题及前后语气类型。类型改变时用 modality_evidence 解释中文为何支持新读法。不能举证则恢复或待核。程序只核对记录、引文和覆盖，不能替代语义裁定。读者仍用 recheck 汇合反馈，另一路意见经 panel_sha256 绑定。
