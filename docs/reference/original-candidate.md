# 原PDF未见统一代码：显式待核候选（不代表身份已核）

默认原PDF检查与此前版本相同。对于主管部门公开 PDF 原附件中实际有准确主体名称和文号、但嵌入文本未见统一社会信用代码的情形，用户可在单篇公共文书窗口开启“仅原PDF：允许嵌入文本无统一代码时按身份待核候选保存”，随后明确确认捕获和登记。CLI 等价：

```
python -B -X utf8 -m lztcore manual-public capture PROJECT BINDING OBSERVED.json --confirm --allow-missing-embedded-uscc
python -B -X utf8 -m lztcore manual-public register PROJECT BINDING CAPTURE --confirm
```

这不是自动通过或补写统一代码。仅当已批准预期与独立来源信息有效，原PDF是明确的官方单篇 .pdf URL，实际完整页数匹配，所有页嵌入文本正常检查，且名称/文号各自匹配准确独立文本行或已知明确标签（仅普通提及不够）、未检出其他代码样式或冲突标注，方在显式启用后保存身份待核候选。检查若遇到时间不确定、混合扫描、文本不可读、冲突或不符合边界仍逐项保留相应待复核状态；不通过重新标记文件类别规避。这个保守检查可能阻挡含其他长代码文本的合法文件；没有自动认证原始字节或源身份的含义。

登记只登记同一实际文书的原始本机复制字节、SHA和候选清单，原证据类型为 `ORIGINAL_PDF`；明确标记 `ORIGINAL_EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY`，原件源URL/真实采集时点保留，打印公告/截图仍分别标记。四表来源索引 `identity_evidence_state=EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY` 和表格证据标签明确显示“统一代码未见于嵌入文本，身份待核”。`verified`、`official_origin_bytes_verified`、`source_identity_verified_by_program`、`full_site_coverage` 均为 false，法律结论为 null；不得自动产生任何查无/通过/实质法律结论。既有严格成功路径、未开启的缺代码拒绝和旧账本格式不变。源文件、原工作区和已冻结版本不改。


原PDF缺码与旁证身份门禁、Office身份待核作业：见 [ORIGINAL-IDENTITY-GATE.md](original-identity-gate.md)。
