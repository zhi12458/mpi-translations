# 跨轮核对

在中文复核、查词完成之后、初译绑定之前，由主持人在 basis.json 设置 `"paired_review":true` 和 `"edit_review":true`。仅为本篇确有歧义的少数关系建立 review_points。使用已有原文、词库及语境，不能预填偏好的译稿或盲评答案。当前仅供主持人在原票封存后处理，不随 packet 发给参与者。保留不带这些字段的旧任务，用旧格式重验，不追认旧稿通过新增核验。

## 登记

下面是格式示意，假设上文写了「山道」，本段写「这些路通往松林。识路，带路。」。定名示例只为演练，真实任务使用实际核定出处。每一处有独立段号和键，多个段落出现同一名目时逐处列出。术语支持下列列表以及 terms.glossary 中带 fr、cell 的词条。

```json
{
  "audience":"一般读者",
  "paired_review":true,
  "edit_review":true,
  "terms":[{"zh":"松林","fr":"la pinède","ref":"演练 C1"}],
  "review_points":{
    "name":{"kind":"term","id":"P002","zh":"松林","ref":"演练 C1"},
    "route":{"kind":"reference","id":"P002","zh":"这些路","prior":"P001","anchor":"山道"},
    "acts":{"kind":"parallel","id":"P002","parts":["识路","带路"]}
  }
}
```

- 定名只登记已查明此处须保留完整形式的名称。程序按词界查整条，忽略大小写、直弯撇号和空白差别。缺项可能源于语法适配或异名，须核，不能由程序定性为误译。若正式用法有变，另存新依据并重新绑定，不回改原始快照。
- 回指记录上文原词及本段指称。以不属于这一类的一个实例核对，比较两处法文，看范围是否扩大或缩小。上文可在本段较早处。
- 并列项按中文顺序分列，法语可以换序。分别引用能辨明每项的短语，不重复占用同一段法文。共用谓词在理由中说明。整句重写也不能省掉各项的读法。

## 逐轮复核

依 [本地操作](local.md)绑定 draft 及各次法稿。初次用 draft 与受审版生成 polish-diff，之后用上一受审版与本版，同时指定 --previous。每轮先不传 decisions 运行 reconcile，查看 point_tasks、pending 和当前 binding_sha256。汇合原票后，在 decisions.json 保留原有 items、previous、binding_sha256 及适用的 back_checks。另将本轮 polish-check 的完整说明数组写入 edits，无改动填空数组。分工试验依然要逐项填语气证据。

以“Les sentiers de montagne… / Ces sentiers mènent à la pinède. Reconnaître le chemin, puis guider les autres.”为例，另加以下字段。

```json
{
 "point_checks":{
  "name":{"action":"保留","reason":"本处指同一片松林，沿用演练词条。"},
  "route":{"action":"保留","quote":"Ces sentiers","prior_quote":"Les sentiers de montagne","excluded":"不含山下的公路","reason":"Ces 紧接上文的山道，未改成所有道路。"},
  "acts":{"action":"保留","parts":[
    {"zh":"识路","quote":"Reconnaître le chemin","reading":"自己认得路"},
    {"zh":"带路","quote":"guider les autres","reading":"领别人走"}
  ],"reason":"两个动作都可分别辨识。"}
 }
}
```

没有可靠法文可引、原文关系仍不确定或定名缺失时填 action 为「待核」或「修订」及具体 reason，留在 pending，不能伪造引句。缺项、误引、同一引句重复顶替多个动作或借用旧轮裁定会拒收。即使文本未变，下一轮仍按同一份定版清单复核。工具只校验出处与引文覆盖。含义、语气、放行及人工审定仍按原有独立流程执行。
