# 中译日 Word 导出

在项目根目录用安装了 python-docx 1.2 的 Python 运行。每版使用单独的输出目录，保留上一版修改记录。

```sh
python3 codex-skills/mpi-translate-ja/scripts/word_ja.py rows.json draft/
```

输入是按原顺序排列的 JSON 数组。将 `inputs/source.json` 的结构字段按 `id` 与 `work/selection.json` 的可见中文合并，恢复换行和制表符后添加同版日文和审定的读音。空表格单元仍按原位置保留。示例仅说明字段。

```json
[
  {"id":"P001","role":"title","zh":"标题","ja":"題名"},
  {"id":"P002","role":"body","zh":"例文","ja":"例文","ruby":[{"base":"例文","reading":"れいぶん"}]}
]
```

- `role` 支持 title、subtitle、author、h1 到 h3、body、quote、source。toc1 到 toc3 通过 `target` 指定同级标题 ID，目录与标题须一致。
- `ruby` 仅列需标注的项目，每项标在本段首次完整匹配处。先人工核对词形、读音和首现范围。不得重叠。表格按 `table` 分组，`row`、`col` 从 0 开始，逐行排列完整矩形。单级十进制 `autonum` 以组名重启编号，对照版每组中日段落只显示一个编号。
- 直接调用 word_ja.py 只生成带工作稿页脚的预览。对应版本通过全部 AI 审校后，用 [分步执行说明](run.md) 中的 finish.py reviewed 命令核验依据并生成待人工审定的交付版本。
- 两份文档分别回读段号、正文、注音和链接。将 `word-check.json` 留作核验记录。使用实际交付文件逐页渲染，检查明朝体、禁则、标题、页码、跨页、原生注音和表格。遇到字体缺字，先核实渲染环境能读取所需中日字体。
