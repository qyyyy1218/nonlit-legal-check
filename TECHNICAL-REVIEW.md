# Round39 本地技术核验与待办分层

## 适用场景
离线检查现有项目的已登记 PDF/图片及 Round35 单篇文书候选证据，**技术一致性并非事实或法律核验**。不联网、不获取登录信息、不改工作流或原文件。输出只能到新目录；运行者选择本地项目及文书。

## CLI
```powershell
python -B -X utf8 -m lztcore technical-review manual "PROJECT" BINDING_ID CAPTURE_ID "NEW_REPORT_DIR"
python -B -X utf8 -m lztcore technical-review ledger "PROJECT" MATTER_ID "NEW_REPORT_DIR" --file "PROJECT/registered/decision.pdf" --expect "PROJECT/expect.json"
```
The integrated module is included in this product; call `python -m lztcore technical-review` from the extracted product directory or use the local workbench. The independent development baseline is not required. The ledger selected path(s) are absolute or relative to the current working directory, not implicit relative to project. Multiple --file accepted, max 20 files, each ≤128 MiB and total ≤256 MiB. No generic directory scan. Core dependency pypdf is existing; This public-core staging edition does not contain OCR execution or model dependencies. Explicit OCR requests are rejected before any evidence access or report output. Images and scanned pages without embedded text remain UNKNOWN and require manual reading. `--include-values` explicitly enables local literal values in JSON; default returns only hashed normalized values plus file/page/line location, extraction method and confidence, without raw text/name; CSV summaries omit literals.

The optional ledger expectation form must be a separate current-project file, pinned to latest task approval:
```json
{
  "matter_id":"M-123",
  "review_revision":"<当前拟查审核版本的摘要>",
  "identity_source":"reviewed_project_record",
  "entity_identifier":"DEMO-ID01",
  "synthetic":true,
  "category":"行政处罚",
  "document_no":"演示罚〔2026〕1号",
  "decision_date":"2026-12-15",
  "publication_date":"2026-12-20",
  "kind":"ORIGINAL_PDF",
  "declared_document_pages":2
}
```
Use `business_license`, `official_register` or `reviewed_project_record` as identity_source; this describes operator-selected independent expectation, not its authenticity. Real identity identifier accepts only valid unified code, never fabricate. `synthetic:true` is demo only. Query source approvals and capture manifest provide independent expectations in manual mode. Without extra expectation form the ledger mode can compare task subject and period; other fields remain unknown as appropriate.

## API
- review_manual(root,binding,run,ocr=False,max_ocr_pages=4,timeout=90,show_values=False) -> dict
- review_ledger(root,matter,selected,expected_path=None,ocr=False,max_ocr_pages=4,timeout=90,show_values=False) -> dict
- save_report(report,out); new normal directory.
- main(argv=None) CLI entry.

Output `technical-review.json` includes `binding_checks`, `files[{file_id,kind_declared,file_sha256,checks}]`, `documents[{document_id,checks}]`, `technical_counts`, `human_todos[{scope,field,action,reason}]`. Checks each include field,status=MATCH|FAIL|UNKNOWN,reason and where appropriate candidates/citations. `technical-checks.csv` and `human-todos.csv` are concise machine-review and human-next-step summaries. MATCH only literal mechanical evidence, not legal clearance. Every result has verified=false, legal_conclusion=null, official_origin_verified=false, full_site_coverage=false; therefore UI must not interpret MATCH as final or change ledger disposition.

## Interpretation and boundaries
- Real PDF embedded text can close specific literal fields; conflicting observations or malformed/ambiguous labels unresolved. Name and unified code distinct; a name mention somewhere in document is not evidence of subject identity. Unique explicitly labeled contradictions in embedded text are FAIL. Historical OCR observations are not a new verification. For date: decision and publication dates are distinct; actual accepted semantic date compared with approved period.
- PDF physical page count plus capture span may confirm local mechanical coverage consistent with declaration, never official document completeness or completeness of search. Screenshot is not official original; even declared original PDF container not origin proof.
- Layout-sensitive multi-label lines, image-only PDFs, low confidence or absent semantic labels may require human review. This edition does not produce OCR observations; retain original source locations for manual reading.
- Actual source bytes, authenticity/authority/current coverage, and legal significance always remain grouped human review; machine passes omit redundant repeated review. No result is legally concluded automatically; no source negative inferred.
- Standalone source accepts no arbitrary external executable; isolated worker re-verifies local project-contained files and sha before parsing, bounded time, existing physical/text bounds. No sensitive content output to portable logs; user-local reports should remain private.


## a9 主工作台与Office
选择已审核企业事项，点击“字段核验”，明确选择当前项目已登记的PDF/图片；可另选当前审批有效的独立预期JSON，未选仅对照项目主体/期间。单篇公开材料窗口的“字段级核验”直接使用真实绑定与采集候选，不用手写独立预期表单。本版只提取嵌入文本，不执行OCR，扫描页和图片须人工阅读。实际结果在本机弹窗显示检查点与去重人工待办，可明确保存到新的私有报告目录。报告文件不可自动当作后续当前核验。
Office输出默认在本项目内实时核已绑定单篇候选与已登记同次归档证据，本版没有OCR导出入口。输出 technical-live-report.json 记录直接实时返回结果，Word只汇总MATCH与尚未机械匹配的字段，Excel完整列出检查及合并工作项；不重复已完成hash与字段人工定位。项目原有登记和法律结论不改变。
本版不包含本机OCR执行。`--ocr` 与 API 真值请求会明确拒绝；`doctor --require ocr` 标记本版不含该功能，不扫描模型。


普通嵌入文本解析保持文件大小、页数及超时约束；超时或扫描页只列明确待核，不视为查询为空。


原PDF缺码与旁证身份门禁、Office身份待核作业：见 [ORIGINAL-IDENTITY-GATE.md](ORIGINAL-IDENTITY-GATE.md)。
