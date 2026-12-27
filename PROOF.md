# 非诉网核助手｜D 离线结果复核 v1

Python 3.11+ 标准库。主控去掉 proof 后调用 proof.main(argv)；直接运行：
```
python -B proof.py check expected.json bundle/result.json
python -B test_proof.py
```
只读，stdout 单行 JSON，返回 0 matched（仅清单一致），3 review（暂停、部分、显式零条），2 invalid（输入、绑定、摘要等错误）。不修改 core，不自动登记。仅用于本机可信单人、已关闭写入的本地目录。

expected.json 必须由主控从独立审核记录提供，不能从结果反推。示例：
```json
{"matter_id":"M01","subject_id":"I01","name":"虚构甲发行人","category":"行政许可","start_date":"2024-01-01","end_date":"2025-12-31","site":"demo.example.org","run_id":"R01"}
```
result.json（示意，摘要占位；实际样本见 demo/）：
```json
{"binding":{"matter_id":"M01","subject_id":"I01","name":"虚构甲发行人","category":"行政许可","start_date":"2024-01-01","end_date":"2025-12-31","site":"demo.example.org","run_id":"R01"},"state":"results","total":1,"page_size":10,"page_count":1,"pages":[{"number":1,"url":"https://demo.example.org/results","captured_at":"2026-12-27T12:30:00+08:00","records":[{"id":"P01","name":"虚构甲发行人","category":"行政许可","date":"2025-01-01"}],"files":[{"name":"p1.txt","bytes":1,"sha256":"<64 lowercase hex>"}]}]}
```
- UTF-8 JSON，字段严格，拒绝重复键。ID 同 a3，run_id 每次新建。category 是审核后的单一查询类别，不由 matter 自动推导；date 按审核的筛选日期口径，闭区间。site 是独立批准的小写完整域名，不含协议；每页 URL 仅 HTTPS 同主机安全路径，无参数、片段、端口或凭据。动态查询保留无敏感信息的规范路径，不能证明原始参数。
- results 必须有正总数、正页容量、向上取整的页数；按序从第 1 页开始，不完整前缀返回 3，缺中页、重复记录或页内数量冲突返回 2。zero 必须 total=0、page_count=1（取证页）、正 page_size、一页空 records 及附件，仍需人工。暂停只传 binding 和 state：login/captcha/authorization/rate_limit/denied/error/unknown。不得把空白或错误页编码为 zero。
- 每页至少一个独立同目录附件，文件名仅 ASCII 字母数字、下划线、短横线加一个小写后缀 txt/pdf/png/html；逐件核长度及 SHA-256。时间带 UTC 偏移且页序不倒退。
- 不是网页解析器。不能判断网页真伪、附件内容是否对应、是否实际登录、筛选是否生效、同名主体身份、证据是否新鲜或总数是否真实。0 也不能证明全站完整或出具法律结论。人工核原件、标识和页面后再按 a3 workflow evidence 逐件登记，保留独立审核记录、清单摘要及原件。

## a4-dot 增补格式
桥接层真实企业在 expected.json 追加 entity_identifier（独立审核统一社会信用代码，校验长度、字符、校验位），result.binding 同值，每条 row 同样追加此字段。仅 .example 合成域可用 DEMO-主体ID。独立低层 proof 兼容无 entity_identifier 的历史清单，名称相符不代表已确认真实主体；真实自然人不应存个人证件号。新增 pending_generation 状态，仅 binding+state，退出3，继续等待而不重提。PDF/PNG基本文件头尾检查由 bridge 提供，仍不能证明可读、页数、OCR或真实性。
