# MPI 翻译技能与术语库

[日语安装说明](distribution/ja/README.md) · [日译提示词](distribution/ja/usage.md) · [安装法语技能](#法语一键安装) · [日常提示词](#日常提示词) · [全部技能](#技能索引) · [术语库与标准](#术语库与标准) · [授权范围](#授权范围)

**中译法支持 Windows 和 macOS。** 已登录 Codex 的用户可以直接复制下方提示词。下载公开资料无需 GitHub 账号。默认流程为 **C＋OMP＋DeepSeek**。所有 GPT 角色由 Codex 直接调用本次选定的模型，初译与润色各用独立会话。OMP 仅用于 DeepSeek，无需在 OMP 登录或授权 OpenAI，也不要向 OMP 提供 OpenAI 密钥。GPT 型号和 OMP 版本不限，按所需功能检查。DeepSeek 分析和复核中文，再与 Codex 各自审校、盲回译。Codex 另做两次独立复审和两类法语试读。默认不调用 MITRA。

**中译日** 使用独立的 `$mpi-translate-ja` 技能。通过专用链接安装，随包提供[日语组审定手册](codex-skills/mpi-translate-ja/assets/manual-20261225.docx)及[中日术语与读音表](codex-skills/mpi-translate-ja/assets/glossary-20261226.xlsx)。公开副本已移除作者信息和本机路径。新译默认 C＋OMP＋DeepSeek，主译与润色由 Codex 直接执行，OMP 仅用于 DeepSeek，Codex、DeepSeek 和 Sakana 独立复核与试读。见[日译安装说明](distribution/ja/README.md)。

中译法、中译日安装新版后，新任务自动检查[签名正式版](distribution/updates/README.md)，续做沿用原任务版本。

## 法语一键安装

打开 Codex，新建对话，复制这段话。更新版本时使用同一段话。

```text
请帮我安装或更新 MPI 中文译法语技能。
请读取 https://raw.githubusercontent.com/zhi12458/mpi-translations/main/README.md 的“法语一键安装”，
按其中“供 Codex 执行”的步骤，自动识别 Windows 或 Mac，准备依赖，校验并运行安装器。
安装 mpi-translate-fr、V2 标准和 V3 术语库，保留已有配置及其他技能。
所有 GPT 角色由 Codex 直接调用本次选定的模型，初译与润色各用独立会话。OMP 仅用于 DeepSeek，无需在 OMP 登录或授权 OpenAI，也不要向 OMP 提供 OpenAI 密钥。GPT 型号和 OMP 版本不限，按所需功能检查。
请直接完成安装，只在系统需要授权时提醒我。
翻譯時嚴格遵守該語種和載體的完整流程。每階段核對實際證據。如需跳步、換流程、合併角色或提前交稿，先暫停，說明原因、替代方案和影響，取得我對本篇本版該項的明確同意後才能變更。未回覆不得視為同意。交付時列明完成項、缺項及已同意的例外。
用模拟短文生成三份 Word 样稿，检查中文、法文排版和独立会话能力。
告诉我样稿位置、通过的检查和未验证项。不要拿私人稿件做测试。
```

**供 Codex 执行**

1. 检查 Git 和 Python 3.12（含 venv、pip）。优先用现有工具或 Codex 自带解释器，缺少时用官方来源或系统包管理器补齐，不替换系统默认 Python。使用能运行本地命令的 Codex 客户端。
2. 在全新临时目录用 HTTPS 按原始字节下载 [install_fr.py](https://raw.githubusercontent.com/zhi12458/mpi-translations/main/install_fr.py)，核对 SHA-256 为 `76c75a7518066f00e4ddbfcd0455fdedd51c46f9dc7401b06fa595f7cd2bc7cb`。不符则停止，刷新主分支说明核实版本。用 Python 3.12 运行 `-I -X utf8 -B install_fr.py --configure`。安装器会从公开主分支稀疏下载法语目录，校验两份资料，建立虚拟环境，运行回归测试及离线演练。无需子模块，无需克隆书稿和译稿。
3. 从输出定位“交付样例”。用可用的 Word 或 LibreOffice 渲染三稿，逐页核对中文、法语重音、页眉、分页和编号。缺字按[字体检查](codex-skills/mpi-translate-fr/references/word.md)处理。无渲染器时先尝试 Codex 自带工具，仍不可用须明确报告。核对会话是否支持不继承历史的独立角色，不能把 CLI 参数探测当成真实译审通过。
4. 默认检查 OMP 功能，沿用兼容版本。未找到时按系统和架构下载 Oh My Pi 官方最新稳定版，核对 SHA-256 后安装在用户目录 `.mpi-fr/bin`。不固定 OMP、GPT 版本或推理强度。GPT 只核对 Codex 的登录和模型权限，OMP 只用于 DeepSeek，无需 OpenAI 登录或授权。DeepSeek 凭据保留在本机。已有 DEEPSEEK_API_KEY 或法语组系统凭据时自动沿用。缺少时在本机密码框输入 DeepSeek API Key，保存到 macOS 钥匙串或 Windows 凭据管理器。可自行购买或联系多语言中心申请。不要发到聊天或写入命令。取消后保留安装，下次需要时再设置。后台自动升级不弹窗。明确要求纯 C 时去掉 `--configure` 并加 `--without-omp`。安装和离线演练不发送稿件，也不调用付费模型。
5. 告知用户新开对话使用 `$mpi-translate-fr`。若暂未发现，重启 Codex 后查看用户目录下的 `.agents/skills/mpi-translate-fr/SKILL.md`。与另一来源的同名技能冲突时保留原件，并报告位置。

程序和样稿位于用户目录的 `.mpi-fr`。同版重装复用环境并生成新样稿。旧版无需卸载。升级先验证再切换入口，失败保留原入口。旧版目录保留，必要时可用已核实旧版的 `entry.md` 恢复本安装器管理的入口。私人文件和译审记录请放在自己的工作目录。

## 检查或更换 API Key

法语正式版 4 起，新开 Codex 对话说「帮我更换 API Key」或「帮我检查 API Key 是否有效」。若同一台电脑装有多个语种，可直接说「帮我更换法语组 DeepSeek API Key」。仅想查本机配置时，说「帮我看看法语组有没有设置 API Key」。

联网验证前会征求同意，只向服务商核实凭据，不发送稿件，不生成译文。新密钥仅在系统密码框中输入。取消或验证失败时保留原设置。若当前使用环境变量，按提示在本机处理该配置，不要将密钥发给 Codex。旧版用户可在新稿自动更新后新开对话，或直接使用上方安装提示词升级。

## 日常提示词

真实任务先核实授权范围。只有获准的中文、对应译文和必要结构会按角色发送到 DeepSeek。缺少授权、额度或指定模型时暂停并说明。要只用 Codex，请明确写“使用纯 C 流程”，无需 OMP 和 DeepSeek。

上传中文原稿，按需注明读者和用途。普通书籍、文章和文档可以直接用下面的短口令。

```text
请用 $mpi-translate-fr 按完整 C＋OMP＋DeepSeek 流程翻译附件，完成全部译审和读者复核，交付三稿及审校报告。
```

### 新译

```text
请使用 $mpi-translate-fr 将附件翻译成法语。
按 C＋OMP＋DeepSeek、V2 审校标准和 V3 中法术语库，完成独立初译、润色、
双路独立审校、双人独立复审、双份全文盲回译、普通法语读者和佛法读者复核。
保持法义准确、导师语气自然，法语简洁流畅。
自动完成修订和复核，交付中法对照稿.docx、独立回译稿.docx、法语清稿.docx、
中文审校报告及待人工确认事项。
```

### 审校已有译文

同时上传中文原稿和法语旧译。

```text
请使用 $mpi-translate-fr 对照中文原文，全面审校并修订附件中的已有法语译稿。
保留原译，按 V2 标准及 V3 术语库逐段检查错译、漏译、增译、法义偏差、
术语及法语母语表达。逐处核对定名、回指、并列关系及改句，完成双人独立复审、双份全文盲回译和两类读者复核。
列出重要修改前后对照及理由，交付三份 Word 稿和中文审校报告。
```

### 验收样例

离线演练《窗边听雨》只验证程序。若要验证真实会话，可用上面的新译提示词搭配以下公开短文，实际译审会使用 Codex 和 DeepSeek 额度。

> **听完再说**
>
> 朋友说起烦心事时，我们不必急着给建议。
>
> 先听他说完，再问问他是否想听我们的看法。

核对“不必急着”和禁止给建议的区别，以及“先听完、再询问”的次序。盲回译仅接收法文，两类读者只看法文与受众说明。详见[各角色任务和证据](codex-skills/mpi-translate-fr/references/local.md)。缺少真实独立会话或证据时只交工作稿并列出缺项。完成 AI 检查后仍标为 **AI-reviewed draft**，具名佛法审校人核准精确法文版本后方可标为人工审定。

## 技能索引

本次一键安装仅注册法语技能。其余入口按各自说明使用。项目路由见 [AGENTS.md](AGENTS.md)，维护资料见[项目手册](readme.dj)。

| 中文材料与目标 | 技能或流程 | 使用说明 |
|---|---|---|
| 法语书籍、文章、普通文档 | [mpi-translate-fr](codex-skills/mpi-translate-fr/SKILL.md) | 新译与修订。含 PPT、XMind、课程辅材，见[格式工作流](distribution/formats/formats.md) |
| 日语书籍、文章、讲座、讲义 | [mpi-translate-ja](codex-skills/mpi-translate-ja/SKILL.md) | [日语工作流](references/workflows/chinese-to-japanese.md) |
| 英语禅语 | [mpi-chan-sayings](codex-skills/mpi-chan-sayings/SKILL.md) | 禅语心灯、禅心七言 |
| 英语课文辅材 | [mpi-supporting-material-reader-gate](codex-skills/mpi-supporting-material-reader-gate/SKILL.md) | 研讨题、复习与实践材料 |
| 英语演示文稿 | [mpi-pptx-translation](codex-skills/mpi-pptx-translation/SKILL.md) | PPT 翻译和修订 |
| 英语思维导图 | [XMind 工作流](references/workflows/xmind-translation.md) | 保留节点、关系和版面 |
| 英语书籍与文章 | [T1-Codex](https://github.com/zhi12458/mpi-strategy-c-codex/tree/main/skills/mpi-strategy-t1-codex) | [迁移提示词](https://github.com/zhi12458/mpi-strategy-c-codex/blob/main/docs/t1-codex-migration-prompt.zh.txt) |
| 其他英语策略 | [M](https://github.com/zhi12458/mpi-strategy-c-codex/tree/main/skills/mpi-strategy-m)、[T1](https://github.com/zhi12458/mpi-strategy-c-codex/tree/main/skills/mpi-strategy-t1)、[C 运行规范](references/workflows/strategy-c-runtime.md) | 按指定策略和版本运行，英语策略 C 与法语流程 C 分开 |
| 中译英安装入口 | [mpi-translate 发行工具](distribution/README.md) | 维护与打包说明，使用独立的安装流程 |
| 通用工具 | [translation-toolkit 技能目录](https://github.com/zhi12458/translation-toolkit/tree/main/skills) | 中文整理、PDF 转 Word、PPT 翻译、术语检索、翻译和复审共六项 |

本机使用的 M2、译前改写及个人快捷入口没有在上述主分支提供可直接安装的独立包。请勿将本机路径或密钥复制给其他人。

## 术语库与标准

| 资源 | 范围 |
|---|---|
| [法语翻译流程标准 202612 V2 · PDF](codex-skills/mpi-translate-fr/assets/法语翻译流程标准202612-V2.pdf) | 29 页，[评分说明](codex-skills/mpi-translate-fr/references/scoring.md) |
| [静心学堂中法术语库 V3 · Excel](codex-skills/mpi-translate-fr/assets/静心学堂中法术语库-V3.xlsx) | 4,015 条记录、3,177 个中文词目，含 164 个多译词目，[分表查证](codex-skills/mpi-translate-fr/references/terms.md) |
| [中英术语资料](references/guide/03%20术语库/) | BAICKZ、DoT、国际静心学堂中英术语对照手册、定稿书目术语库 |
| [导出表与 DuckDB](references/guide/03%20术语库/_output/) | 已发布的 CSV、工作表描述及数据库 |
| [SQLite 与检索脚本](https://github.com/zhi12458/translation-toolkit/tree/main/terms-database) | toolkit 术语查询工具 |
| 中日术语与读音表 | [使用规则](codex-skills/mpi-translate-ja/SKILL.md)，工作表原件单独提供，本次未上传 |

法语公开副本去除了个人属性和保存路径，保留原文、工作表和行号。公开文件 SHA-256 如下。

```text
31e34c748cea5c7f8f621b21817d32adc99e5a07a65aff2d2df24f2486411cab  法语翻译流程标准202612-V2.pdf
b8b3eac62ade9b593c90b3d62cf15b290a4e6fa06fff017d41d926d694b61e8a  静心学堂中法术语库-V3.xlsx
```

## 授权范围

[MIT 许可](LICENSE)仅覆盖许可文件列明的、贡献者有权授权的原创 Python 代码。文档、提示词、标准、术语资料、原稿、译文及第三方内容保留各自权利。本次公开提供 V2、V3 供下载和配合流程查阅。其他用途请按相应权利人的授权办理。子模块和关联仓库遵循各自的许可。
