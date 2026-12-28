# 项目事项到历史四表（Round45）

工作台打开已存在的本机项目，点击“导出历史四表”。预览显示任务ID、主体ID与名称、身份角色、批准期间、站点及队列状态。每一行的表/分组默认空白。选中一行或多行，明确选择四表分组并确认；尚有任何未确认行时不能导出。单篇公开材料另列，不能视同该主体的全站结果。未知站点和无分站事项亦保留为待确认行。点击详情查看已登记材料相对路径、摘要、实际采集来源/时点和排除原因。

导出仅在本机新目录。窗口默认选择通用四表，不需要历史模板；仅符合既有历史角色范围的项目可明确选择历史格式并提供经批准的固定 SHA 空白文件，不接收客户原始工作簿作为模板。取消模板选择或最后确认不输出。旧JSON方式仍独立提供。CLI亦可使用内置普通四表布局：

```powershell
python -B -X utf8 -m lztcore project-map preview PROJECT NEW_PREVIEW.json
python -B -X utf8 -m lztcore project-map export PROJECT NEW_PREVIEW.json NEW_REPORT --map R00001:1:1 --map R00002:3:4 --confirm
# 每一行必须有且仅有一项 --map，目的地为 行ID:表序号:组序号，可增加 --historical BLANK.xlsx
python -B -X utf8 -m lztcore project-map gui PROJECT
```

预览是只读当前项目快照，绑定项目数据库身份、队列、审批版本、事项主体角色期间及实际证据，不允许跨项目复用、不允许修改预览JSON伪造。导出前、中、后重新生成并比较快照；项目、审批、来源文件任何变化均停止，原项目不变，原报告不覆盖。实际证据仅接受当前同一事项批准绑定的同次归档或单篇公开候选、且已在本机登记、路径及原字节SHA一致的 PDF/PNG。登记但未定位、撤销批准、跨事项、断链、清单/JSON、未支持格式、重复登记均列为排除原因，不访问未知路径或商业候选。URL与采集时点仅来自相应本机已绑定的操作员采集记录，敏感/不合规URL不导出，合成演练不声明真实来源。导出状态只有待核、受阻、部分，永不生成自动查无/通过/法律结论。`queried_at` 并非采集时点，故不代填。

`project-mapping.json` 明确记录每一行映射、事项和主体/角色/期间、批准版本、站点、排除原因、登记文件摘要。导出 manifest 纳入该文件 SHA；`layout-check --tree --pin MANIFEST_SHA` 同时核对映射与四表成果、证据索引和相对链接。但未签名本地账本不能证明原始官网真实性，已获登记不等于已核。历史模板非发行物、客户成果和真实登记资料不进入源码包。现阶段逐行/多选映射，不自动推断法律类别；尚无跨历史项目的自动匹配。

## Round47: evidence representation and provenance

- For a locally registered manual single-document capture, the mapper now requires the **exact registered** candidate manifest filename, byte count, SHA-256 and same task binding/capture note. A rewritten expected/observed manifest with recomputed hash is not sufficient. Candidate must remain registerable and current approved revision must match. Existing bridge archive audits remain mandatory.
- The output ledger, source_index.json (schema 2 when these records exist), and project-mapping.json carry bound source_metadata: manifest SHA-256, declared representation and declaration basis, capture time, declared document number, date basis/decision date/publication date, category and page range/total when available. Excel evidence cells show the representation and page range. HANDOFF manifests have page numbers but do not declare the file representation; label UNSPECIFIED. No format is inferred from file suffix.
- ORIGINAL_PDF means the operator declared official original PDF, not authenticated official bytes. Every bound record explicitly sets official_origin_bytes_verified, source_identity_verified_by_program and full_site_coverage to false; mapped task status is unchanged. Synthetic source URL is suppressed, and synthetic marker is retained independently. Existing PDF/PNG mapping format limit remains; JPEGs or other unsupported files are excluded with a recorded reason, not silently converted.
- Ordinary safe source URLs may be retained; query strings must be empty or literally lang=chi, with no fragment. Credential-like names, percent-encoded paths, obvious standalone mobile/ID-shaped numeric paths and long mixed alphanumeric opaque path segments are conservatively omitted. Exclusion reason SOURCE_URL_NOT_EXPORTABLE is stored without the rejected URL, while declared timestamp can remain; no sensitive URL is printed in errors or copied to this output. This is a conservative heuristic, not a complete personal-data detector; operators still review private output before sharing.
- Source index schema 1 is unchanged for earlier output that lacks structured source metadata. Existing mapping schema identifier remains the same and older mapping audit without evidence_sources continues to validate when ledger has no structured source metadata. New audit cross-checks the ordered evidence source metadata against the ledger. No government site is queried by this feature; no PDF originality, full-site negative result, or legal determination is inferred.

### Round47-r1 historical pinned layout

The approved blank historical template uses a separate layout-preserving renderer. Its linked result cell now also includes the same declared representation and page-range (or handoff page) label. No URL, document number or free text from structured source metadata is inserted into that cell. All declaration metadata is validated before creating the destination workbook. Old evidence with no structured declaration keeps its original label.
For the private pinned blank template acceptance test, set LZT_R47_HISTORICAL_TEST_TEMPLATE to the approved local blank.xlsx (SHA256 9f506119ad74d9b6ac1fb0705295e3802d1d97d3c6a8e16f5e606d2afdd76823) before running test_project_mapping.py. The actual private template is never embedded in this candidate ZIP.

## Round48: large local workpaper responsiveness

- The actual desktop project mapping window and the project-map GUI entry launch the preview and export in a background local worker. Assignment, details and export are disabled while working; stage and registration-count progress are displayed. Cancel is cooperative: up to four currently running independent manual-capture inspections, or one running copy/workbook creation, may finish before it takes effect. If the atomic publication has already completed, the completed report is shown rather than claiming cancellation. Closing the window requests cancellation. No worker accesses Tk controls. Refresh requires reconfirming every assignment; preview failure leaves mapping unavailable until refreshed.
- Export performs a complete current-evidence preview and matches it to the user's confirmed preview. Two additional snapshots check all full structural and approval/queue bindings, registration receipt, official manifest hash, source file SHA and path constraints; they intentionally do not repeat the expensive semantic extraction of identical manual-PDF bytes. Staged copies still have SHA verification and workbook archive validates the containers. The final structural/byte snapshot is after archive and audit creation, immediately before publication. No persistent inspection cache, no new evidence by merely knowing a SHA, no weaker result classification. Hash-only comparisons cannot turn an unregistered or mismatched manifest into a candidate.
- The process uses temporary staging and promotes only a completed destination. A cancelled or rejected operation before publication leaves no partial output. Project files are read-only to mapping. Trusted local operator model remains; no protection against a simultaneous malicious process able to replace the whole project database and workspace between the last check and rename.


原PDF嵌入文本无统一代码的显式待核候选路径及边界：见 [ORIGINAL-CANDIDATE.md](../reference/original-candidate.md)。

## Round53 integrated scope/performance/original candidate
The explicit original PDF missing embedded USCC lane remains candidate-only. Export performs current full reinspection, including candidate-detail extraction, before fast structural/registration/byte checkpoints. The latter recompute candidate flags only from the exact registered manifest and unchanged bytes; any rewritten manifest, changed bytes or changed approval fails, and identity state is never MATCH. The candidate-only identity label is displayed in both generic and approved historical workbook linked cells.

## Round79: bounded independent local inspection workers
Full manual-capture preview now schedules up to four fresh independent checks per active preview, preserves registration ordering, and rechecks each completed result against current approval, manifest, registration and all attachment bytes before accepting it. Single captures and structural-only checkpoints remain serial. Export still runs a new complete preview and two structural/byte checkpoints; no persistent cache or weakened evidence classification. Cancellation prevents further scheduling but already-started bounded parser processes finish or time out. This is a per-preview limit, not a global machine budget.
On one immutable synthetic project (115 PDFs, 692 PDF pages and 7 PNG, 122 linked artifacts), actual paired hidden desktop GUI testing measured preview 94.940 to 26.410 seconds and export 109.347 to 41.485 seconds. All 122 archived source bytes and source-index, ledger and mapping objects were exactly equal. All 353 source files remained unchanged. Peak sampled process-tree RSS increased from 90.85 MiB to 192.87 MiB. These measured local results are not a guarantee for scans, large PDFs, different computers or simultaneous projects; no customer files were used. Existing project type, candidate identity, restricted scoped-zero and manual authorization boundaries remain unchanged.



## 本地导出权限错误与恢复

四表导出在当前项目审批/原件摘要复核后，先生成同父目录下的私有临时材料，最终以原有目录改名发布到不存在的新目标；不会覆盖已有目录。若权限错误（例如文件正被另一程序占用）导致退出码 2，四表 CLI 仍返回 error=PERMISSIONERROR、verified=false，同时说明本次输出阶段，不报告成功：

- OUTPUT_NOT_PUBLISHED_ABSENT_AT_CHECK：发布未完成，检查时未见已核准的新目标目录；这只是检查时状态。关闭占用文件的程序、选择有权限的新本地目录，重新预览并明确确认，不自动重试。
- PUBLISHED_CLEANUP_FAILED_REVIEW_REQUIRED：最终目录改名已经返回成功，随后临时目录清理发生权限错误；不能视为导出成功或认定目标完整。先人工检查原目标、manifest、归档链接和摘要，勿覆盖或删除。
- OUTPUT_STATE_UNCONFIRMED：未能确认目标状态，例如尚未核对输出路径、目录不可读、已有目标或其他本地访问异常。先检查目标是否存在；存在则核对材料，不覆盖；确认不存在后另选新目录重新预览确认。

提示不打印本地路径或原系统异常文字。残留临时材料可能包含真实私有证据，不可上传、不可广泛自动删除；由有权操作者在关闭占用后明确核对清理。桌面提示同样不把权限错误当作导出成功；失败后的重新导出须刷新预览。原项目台账、既有报告及审核门禁不改变，不能据此作出核查结论。 
