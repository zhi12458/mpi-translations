# 本地操作与证据

在 MPI 项目根目录运行，工作目录置于仓库外。使用有 python-docx 1.2 和 openpyxl 3.1 的 Python 3.12。安装版以技能入口给出的项目根目录、解释器与技能路径为准。以下是 sh 示例，Windows 用同一解释器的完整路径执行等价命令，设置 PYTHONUTF8=1，写 JSON 时使用 UTF-8，避免旧版 PowerShell 重定向成 UTF-16。脚本只写新文件，命令行重定向也要使用新路径。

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

basis.json 存在同一目录，含 audience、terms 和可选的 applicability。只放本次适用的术语、定稿范围、理由和出处。另留术语库摘要及完整查证记录。对易引起歧义的词另设顶层 [term_watch](feedback.md)，仅供组织者查核。可用 `{"audience":"普通成人读者","terms":[]}` 表示确认无专项术语。各评分项适用编号和理由按 [评分说明](scoring.md) 确定。

```sh
"$PY" -B "$WF" analysis "$JOB"
# 将 focus_units 与独立中文复核者的清单核对，漏标先补齐
# 把核对后的 analysis_sha256 及对应法语段组写入 translation.json
"$PY" -B "$WF" bind "$JOB" v1 "$RUN/translation.json"
```

translation.json 形如 `{"analysis_sha256":"中文分析摘要","groups":[{"ids":["P001.1"],"fr":"Ne vous pressez pas de sortir."}]}`。同段相邻单元可合为一组，一个组也可以有多句法文。每个原文单元只出现一次。段内按组用一个空格连接，若分组会破坏标点应合并。禁止把段落、脚注直接并掉。版本目录中的 version.json 包含原文、法文、语义单元、评分范围和版本摘要。检查编号不等于确认译出了全部意思。

同一段中需要分行的相邻单元放在同一个 groups 条目的 fr 内，用内部 LF 保留停顿。组首尾的空白会被移除，相邻组之间插入普通空格。先核对绑定后的实际法文再发审。分行不拆中文编号、不合并 focus，也不改变 V2 分母。增删段内 LF 会改变法文摘要，按改稿重新绑定和复核。

## 3　逐个角色隔离

每次在新目录准备 packet。前三个角色在相应材料准备好时就能开始，不传版本。其余角色指定已经冻结的受审法文。保留独立会话的原始证据。禁止继承主会话、访问工作目录或读取其他稿件。只向相应角色提供 input.json 的内容及中性任务说明。使用本机独立会话时，可以把这两项单独放入无标识的临时目录，给出中性读写位置。原始文件名、项目路径、版本标签和其他会话的内容不得外传。

法语流程 C 的 draft 和 polish 分别用新的 Codex 会话。两者使用 [法语编辑原则](../SKILL.md)，润色者只看本次译稿及其依据。记录具体改动、尚待核实的术语和是否需要 MITRA，避免把比较稿或模型信息带入。若另查参考，锁定润色稿后按[实际改动核对](mitra.md)比对两个绑定版本。整节朗读检查放在润色和纯法语阅读中，不改 V2 分母或准入标准。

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

**独立初译**　依所给定版中文、分析、受众和适用术语译出全文。按所附法语编辑原则先写能自然说出口、意思完整的句子。保留简洁的标题、平行定义、引导动作及有意的重复。难词先用准确搭配和上下文说明所指，避免另造解释。译名与原义难以兼顾时，在正文外列原录、备选与依据。

**对照润色和修订**　按所附法语编辑原则核义后，保留实际分行，暂时只读法文，连读整节。分开听段落转折、讲者口吻和对话节奏。标题和并列定义先听一遍能否分清各项。遇到长串名词、重复框架或插入解释，试读一个保留原术语和逻辑的短句。若读者仍能一次复述就取简洁者，否则恢复必要线索。连续追问从首问读到末答，短对话连读问句和回答的开头，检查提示语是否妨碍接话。再对照中文核对改动，尤其查省略的对象、比喻的动作、引语和作者结论的范围。试用普通法语复述标题、术语密集句和多步指引。比较首现、复用和结语。反查动词和程度词是否加重或减弱，解释或省略是否多含、排除或断定了原文没有限定的意思。主要改动写明段号、原词与改词、帮助读懂之处及中文依据。短标题或口头引导有两种可行说法时，正文外简记首次听到的意思、较自然的说法和回查后必须保留的限制。只将审定的当轮法文交下一角色，隔离这些取舍记录。

**全文回译**　请只读所给法语全文。按原顺序把每一块译成中文，标题、重复目录、引文、例子和注释都要保留。法文有歧义时保留歧义，不推测中文底稿或补充说明。逐一译出法语的并列、否定、因果和限定，即使熟悉相关经文也不要凭记忆还原。输出 JSON 字符串数组，每个法语块对应一个中文字符串。

**中法审校和复审**　逐段独立审查中文的每个意义是否保留，再从法文反查是否有多出的判断。核对主语、比喻、程度、限定、因果和引文归属。即使句子通顺，也查是否多作断言、扩大适用范围、排除原文允许的读法或改变力度。按正常语境给出具体依据。连读整节，检查说话人、引文与解说的衔接和法语习惯，另核版式。区分确有证据的偏差、风格偏好和证据不足。对照词条与本句实际读法。即使完全照录，也要检查题名预期、动词力度、概念及前后照应。按 [V2 对应编号和项目](scoring.md)列出原句、原因、改法、级别及是否必改。coverage 填原文段号（如 P003），另列优点和缺失资料。对每个 focus 单元号（如 P003.2）按[专项核对](passages.md)的审校任务与 checks 格式提交独立意见。无标记处也要查增漏，发现漏标交审译者补核。只在 checks 数组中填写已标记的 focus 单元。没有 focus 时省略 checks，普通段落的双向核对证据放入 evidence。各自返回 coverage、strengths、issues 数组，另附 evidence。主持人须附上适用的评分项目、编号规则和字段格式，勿只给文件链接。

**法语阅读**　Pour chaque dimension, notez d’abord le passage le plus exigeant et son effet réel. 5 : lecture immédiate et précise, justifiée par un exemple ; 4 : légère friction sans perte de sens ; 3 : relecture nécessaire pour comprendre ; 2 : ambiguïté persistante ; 1 : compréhension empêchée. Une simple préférence ne justifie aucune baisse. Évaluez séparément les dimensions.　Lisez chaque section d’une traite, dans l’ordre, pour le public indiqué, sans consulter d’autres documents. Avant de lire le début, notez ce que le titre vous fait attendre. Dites si la suite confirme cette première impression. Résumez ce que vous comprenez. Reformulez avec vos propres mots les passages qui demandent un effort. Qui fait quoi, à quelle condition et dans quel ordre ? Si votre interprétation change en cours de lecture, indiquez les deux lectures et ce qui vous a fait changer d’avis. Quelles distinctions retenez-vous à la première lecture ? Si un mot vous arrête, dites ce que la phrase vous permet de comprendre et ce que vous déduisez de vos connaissances. Distinguez le découpage du texte, le naturel de la voix et le rythme des échanges. Où faites-vous une pause ou revenez-vous en arrière ? Dans une suite de questions, comment passez-vous d’une réponse à la question suivante, puis à la conclusion ? Dans un échange bref, qu’entendez-vous dès les premiers mots de la réponse ? À la fin d’une citation ou après une coupure, qui reprend la parole ? Situez chaque difficulté, citez l’extrait tel qu’il figure dans le texte, ponctuation comprise et dites ce que vous avez compris à la première lecture. Examinez la compréhension, la clarté, le naturel, la cohérence, les transitions, le registre, les repères culturels et le confort de lecture. Distinguez les obstacles des préférences. Vous n’avez pas à réécrire le texte ni à juger la doctrine. À titre d’essai, notez sur cinq la compréhension, le naturel, la cohérence et la cohésion, l’adéquation stylistique et culturelle, puis l’expérience globale. Justifiez chaque note par un exemple précis. Répondez en JSON. Dans `understanding`, résumez votre lecture. Dans le tableau `observations`, indiquez pour chaque remarque la position du bloc (`position`, entier à partir de 1, titre compris), un extrait continu et exact (`excerpt`), votre lecture (`comment`) et la catégorie (`risk`, « obstacle », « préférence » ou « réussite »). Incluez votre première impression du titre s’il y en a un. Dans `ratings`, donnez les cinq notes dans l’ordre indiqué, avec `position`, `score` et `evidence`.

### 记录与核对

```sh
D="$JOB/records/back"
"$PY" -B "$WF" packet "$JOB" back "$D" --version v1
# 另存返回结果为 D 下的 response.json，实际会话信息为 identity.json
"$PY" -B "$WF" record "$JOB" "$D" "$D/identity.json" --version v1
"$PY" -B "$WF" audit "$JOB" "$D" --version v1
```

identity.json 需记录 mode、provider、model、effort、session 和 settings。真实记录使用 observed 和实际返回的配置，未披露的值如实说明。原始请求、模型响应及调用凭据中的非敏感元数据独立存档。不要保存密钥。正式审校须交叉核对会话来源。脚本只能检查所列记录中的输入、输出、版本和会话标识，无法证明外部会话没读过其他内容。

默认 audit 只检查传入的记录。日常新译需核对十个独立会话（含同版两名复审者），含初译的 draft 版本与最终版分开核验。历史演练仍有九个角色。单版完整演练加 `--require-all` 核对九个角色是否齐全、会话是否独立及模拟记录是否混入实测。实际分轮修订时，把同版角色一起传给 audit，按上表逐个核对所有阶段。早期稿件的润色等按当时版本单独验，跨版本另核对会话不复用。若同一目录有多个版本的记录，不要使用通配符混传。若前置材料变化，旧记录不再对应新版本。

## 4　评分复核、交付与改稿

核实实际请求中的任务和材料相符，例如回译请求只有回译指令和法文。错发、混入其他角色提示或返回类型不符的结果隔离后重做。先封存双语独立意见，再对照回译核实。按 [V2 复算](scoring.md) 将每轮问题、范围、受审版本、复核与核销依据写入独立评分输入。新会话不可预看上一轮意见。复核报告保存为对应版本的 review.json，读者材料生成前会检查报告摘要、范围、版本和准入结果。先核对完整审校记录和本版盲回译差异，处理实错及重大疑义后才发出读者材料。

```sh
"$PY" -B "$SK/scripts/scoring.py" score "$JOB/v1/review-input.json" > "$JOB/v1/review.json"
"$PY" -B "$WF" packet "$JOB" general "$JOB/records/general" --version v1
"$PY" -B "$WF" packet "$JOB" informed "$JOB/records/informed" --version v1
# 收齐两类试读后按下文运行 feedback，导出时使用与清稿对应的独立回译
"$PY" -B "$WF" export "$JOB" v1 "$D" "$RUN/working-v1"
R="$JOB/records"
"$PY" -B "$WF" feedback "$JOB" v1 "$R/recheck" "$R/back" "$R/general" "$R/informed" \
  "$RUN/example/comparison.json" --decisions "$RUN/example/decisions.json"
"$PY" -B "$WF" verify "$JOB" v1 "$D" "$RUN/working-v1"
```

按[本版反馈核验](feedback.md)运行 `feedback`，先取清单，再传入逐项裁定。与 V2 分开报告，未结项保留原判及处理依据。导出只生成工作稿。另写审校报告，格式可参考离线演练输出。按 [Word 核验](word.md) 逐页确认。版本或输入不符时保留原证据，重新建立受影响的材料和审校记录。用新版本号和新目录导出，保留批注及早期稿件。不能凭导出成功、摘要相同或模拟结果宣布通过。

## 润色逐段核验

沿用原初译和润色说明。锁定候选稿后用 polish-diff 提取改段，主持人按实际差异另记收益和含义范围。段内多句分别核对。核验表不进入初译或润色输入。主持人用两个经 bind 固定的 version.json 和说明数组核对，未改填空数组。例子只示格式，勿转给盲评人。

```json
[{"id":"P002","zh":"也许","before":"il va","after":"il pourrait","gain":"恢复可能语气","scope":"没有断定一定发生","verdict":"保留修改"}]
```

```sh
"$PY" -B "$WF" polish-diff "$JOB/draft/version.json" "$JOB/v1/version.json" > worksheet.json
# 另存 notes.json，逐项填写 gain、scope、verdict 后核验
"$PY" -B "$WF" polish-check "$JOB/draft/version.json" "$JOB/v1/version.json" notes.json
```

verdict 另可填「恢复原译」「待核」。pending 非空时新建版本处理，再与初译复核。核验只检查段落覆盖、引句与取舍记录，不能证明判断正确。独立审校者不看润色说明，另核法文是否排除了原文允许的情形，或把状态改成动作、印象改成意图。封存后由主持人核对两方证据。

## 两人独立复审

日常任务定版前在 basis.json 设 `"paired_review":true`，两次复审均使用 recheck。保留历史单审回放及离线模拟。仅在分工对照试验中设 `"split_review":true`，已包含双审门禁。此时由 recheck 逐项核对增漏，semantic 核对法义与语气，均对全文负责。每版在版本目录下保存 bilingual（初审）、recheck 和 second（日常角色 recheck，分工试验角色 semantic），各自 packet 和 record。两名复审者不能参与该稿翻译、初审或前轮审校。分工试验按各自输入包的 focus_instruction 分工，用相同的正文、术语与量表，各自读完全篇、独立成文、封存后再汇合。不得看旧版、他人意见或分数。全程另用 audit 核对角色及会话。

复审时先按法语复述主语、动作和所指。抽象活动是否会被当成实体？状态是否被写成动作，回答是否被固定成方法？区分合理诠释、偏好和实质错译。指出哪几个原词产生哪种实际读法，上下文能否排除。法语证据取能辨识本义的连续短引，逐字保留大小写、撇号与空格。定位时优先用句中有辨识度的原词，不得改写或在 JSON 内嵌入修正表达式。先交齐全部 focus 的双向证据。错引或漏项保留原记录，用新会话补做完整审校，不把格式错误计为翻译错误。

```sh
"$PY" -B "$WF" reconcile "$JOB" v2 --previous v1 > pair.json
"$PY" -B "$WF" reconcile "$JOB" v2 --previous v1 --decisions "$JOB/v2/decisions.json"
```

首轮省去 --previous。工具按初审、左、右各自复算原票，未核销的原票不可直接用作准入。both 只说明两人标记同一单元，另查根因是否相同。only_left、only_right 含单方必改或待查。unchanged_vote_changes 只比较法文整段未改时两人标记数的变化，不说明翻译变差。逐条对照新增证据和上下文。旧裁定已有依据且没有新证据时保留原句；确有实质风险仍须重开。分歧不能靠平均分、重复投票或选择最高分消除。

decisions.json 包含 binding_sha256、previous（首轮省略）、items。items 用 signals 的逐条编号为键，例如 `{"left.1":{"action":"保留","reason":"说明中文及法语证据","counterevidence":"指出反证和范围"}}`。每条均须填写理由。必改或待查若保留，必须有逐句反证；有争议的重大法义交具名人工裁定。修订或待核均阻止送读。修改另建版本并重新盲回译、初审、两人复审。完整保留两票和既往裁定，分别记录各轮分数。按已核定证据另作 V2 复算，不更改原始意见，不用此项核验代替 V2。阅读时重新核验原票与裁定并绑定其摘要。反馈沿用 recheck 目录，另一份原票由配对核验覆盖。

## 改句取舍

仅用于译稿封存后的核验和裁定。先核对增漏、错义、逻辑和语气。读者或复审提出具体错误读法时，复述该读法，核实上下文能否排除。若是改稿引入的问题，优先还原能准确表达的原句。初译也有问题才另拟。语感偏好没有明确误读或阅读障碍时只记入报告。不要因为同一段的一个问题，连带重写其他句子。

- **抽象法义先辨词性和所指。** 判断原句说的是修行活动、认识方式、状态、对象还是行为者。逐句按普通法语读回，特别查代词加关系从句是否凭空产生一个实体，名词化是否把过程说成物件，介词是否把回应说成手段。并列概念要能分别复述。若有两种合理读法，保留语境允许的空间，记录选择与依据，不用预设词对替换。
- **换词先试边界。** 先举一个中文容许的情形，换成拟用法语后它还成立吗？再反查法语是否多出动机、对象或身体动作。特别区分一般需要与一时欲望、呈现的印象与主动证明、内心状态与身体姿势。上下文已限定时写出依据。不要用固定词对替代语境判断。
- **逐句择优。** 连读整段后分别指出每个变动解决了什么问题、可能丢掉什么。保留初译中准确有力的句子。仅换同义词、没有可说明的收益或改变原义时恢复原句。初译本有错误则另拟准确说法，不因短而保留。

同一段内逐一核对所有改处，包括审校后修订。先列原句具体问题，比较改前、改后与中文各自允许的读法。若谓词、所指或语气类型改变，给出原文依据并复核。依据不足则还原原句或列待核。没有改动的段落也要查初译自身的增漏。

分工模式下，初译绑定为 draft。首轮对照 draft，后续用 --previous 指定上一轮版本。封存后由协调者对照改稿，在 decisions.json 的 edits 中按 polish-check 格式列全所有改段，包括没有收到意见的改段。另填 problem、modality_before、modality_after，分别说明原句问题及前后语气类型。类型改变时用 modality_evidence 解释中文为何支持新读法。不能举证则恢复或待核。程序只核对记录、引文和覆盖，不能替代语义裁定。读者仍用 recheck 汇合反馈，另一路意见经 panel_sha256 绑定。
