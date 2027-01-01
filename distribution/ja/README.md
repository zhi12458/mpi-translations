# MPI 中译日安装与维护

已登录 Codex 的用户使用维护者发来的完整安装提示词。推荐 Python 3.12，支持原生 macOS 和 Windows。无需登录 GitHub 或安装英译工具。安装完成后打开新对话，按[五条使用提示词](usage.md)选择任务。

## 安装内容

新译默认 C＋OMP＋DeepSeek。安装提示词使用 `--with-omp --configure`，保留已有兼容 Oh My Pi，缺少时校验并下载与平台匹配的官方稳定版。所有 GPT 角色由 Codex 直接调用本次选定的模型，初译与润色各用独立会话。OMP 仅用于 DeepSeek，无需在 OMP 登录或授权 OpenAI，也不要向 OMP 提供 OpenAI 密钥。GPT 型号和 OMP 版本不限，按所需功能检查。Sakana 保持直连。旧任务保留原记录，若原路径要求 OMP 调用 GPT，暂停并说明，勿自动续跑或改写凭据。

- 安装器从同一 Git 提交打包日译规则、手册、术语表及校验器，下载一次即可获取匹配的版本。专用链接不公开列出，收到链接的人都可以下载和转发。
- 入口位于用户目录的 `.agents/skills/mpi-translate-ja/SKILL.md`。程序在 `.mpi-ja/v-*`，离线样稿在 `.mpi-ja/demo-*/样稿`。可用入口指明的 Python 运行技能下的 `scripts/credentials_ja.py --configure` 补充缺失密钥。系统凭据服务名为 `mpi-ja-deepseek` 和 `mpi-ja-sakana`。已有环境变量优先，旧项目路径参见[运行说明](../../codex-skills/mpi-translate-ja/references/run.md)。
- 使用相同安装提示可复核同版。升级先验证再切换，已有同名自定义入口会保留。回退前先核对当前入口与对应版本的 entry.md 一致，备份入口，再用上一个已验证版本的 entry.md 恢复并新开对话。保留工作目录、译稿和授权记录。

新版在独立环境安装 cryptography，用于核验[正式版签名](../updates/README.md)。新任务自动检查，续做保留原目录。

## 检查或更换 API Key

日语正式版 3 起，打开新对话说「帮我更换 API Key」或「帮我检查 API Key 是否有效」。也可直接指定「帮我更换日语组 Sakana API Key」或「帮我检查日语组 DeepSeek API Key 是否有效」。如果安装了多个语种，先确认目标组别。每次只操作所选服务。

只问是否已设置可以离线检查。联网验证需另行同意，仅验证凭据，不发送稿件，不调用生成模型。新密钥只在系统密码框输入。取消或验证失败时保留原设置。若使用环境变量，按提示在本机处理该配置。旧版用户可在新稿自动更新后新开对话，或用最新安装提示词升级。

## 构建与发布

在干净、已提交的仓库根目录运行下列命令，输出文件放在仓库之外的私人目录。安装测试临时安装依赖，不读取系统凭据或调用译审模型。

```sh
python -X utf8 -B -m unittest discover -s codex-skills/mpi-translate-ja/tests
python -X utf8 -B distribution/ja/test_installation.py
python -X utf8 -B distribution/ja/build.py "$OUT/mpi_ja_setup.py" "$JA_CHANNEL_ID"
```

核对两平台测试结果，检查原稿、路径和凭据没有混入。经授权后只发布安装器到独立的不公开列出 Gist。匿名下载原始文件，逐字节和 SHA-256 比对通过后，在私人目录把 prompt.txt 的 @URL@ 与 @HASH@ 替换为实际下载地址和摘要。不要提交带链接的提示词。停用下载时撤下对应 Gist 并检查缓存。已下载的副本不会一并撤回。
