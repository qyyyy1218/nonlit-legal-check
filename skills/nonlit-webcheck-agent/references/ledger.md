# 工作台交接协议（本地）
项目目录由用户指定，所有账本在该目录的 .netcheck-agent/ledger.json，证据在项目内。工作台刷新只读账本；关闭工作台不影响 Agent，不能主动派单、发模型请求或修改结果。

## 任务 CSV
使用 UTF-8（可含 BOM），列必须为 id, target, site, query, start, end, status。id 是稳定编号（字母、数字、下划线、-），site 是具体官方入口的 https URL（不含凭据），start/end 为 ISO 日期或同为空（仅明确无期间任务）。status 初始只允许 PENDING、EXCLUDED；任务须由经办确认后进入清单。用户提供 Excel 的，先复制并明确映射这些列后保存 CSV；不要把尚未确认的范围作为可执行项。EXCLUDED 可记录排除，不能查。

## 命令
在项目目录以技能实际安装位置调用脚本：
```powershell
$helper = "<实际 Skill 路径>/scripts/ledger.py"
python -X utf8 $helper init --project "<项目目录>" --csv "<原始确认CSV路径>"
python -X utf8 $helper list --project "<项目目录>"
python -X utf8 $helper set --project "<项目目录>" --id T001 --status RUNNING --note "已核对入口与范围"
python -X utf8 $helper set --project "<项目目录>" --id T001 --status BLOCKED_LOGIN --note "需要本人登录官网"
# 授权完成后由 Agent 观察正常页面并重新标为 RUNNING
python -X utf8 $helper set --project "<项目目录>" --id T001 --status CAPTURED --note "本次条件下可见候选，待复核" --source "https://官方实际结果网址" --at "2026-12-30T15:20:00+08:00" --pdf "证据/T001-query.pdf" --png "证据/T001-query.png" --original "证据/T001-original.pdf"
python -X utf8 $helper list --project "<项目目录>"
```
禁止创建或捕造采集时间、源网址、图片和 PDF。同名和疑似结果在 note 中明确“待律师复核”并保留证据，不默认跨站排除。CAPTURED 强制真实本地 PDF/PNG 已存在且可哈希，仍须实际目视核验及 V2 门禁；脚本仅检查基本文件类型和路径。看到真实部分结果但覆盖、下载或证据不完整时选择 PARTIAL，必须记录源网址、带时区观察时间，可同时登记已取得证据。仅到达入口、未提交或没有结果应标 ERROR 或实际 BLOCKED。登录链接存在不代表强制登录。终态不自动改为新查询；新增核查轮次建新项目/新批次（保留历史）。
状态：PENDING 待查；RUNNING 查询中；BLOCKED_LOGIN 登录；BLOCKED_CAPTCHA 验证；BLOCKED_AUTH 授权；BLOCKED_INPUT 缺已确认的必填查询字段；BLOCKED_ACCESS 拒绝/限流；PARTIAL 仅部分证据；CAPTURED 已采集候选；ERROR 失败；EXCLUDED 排除。


## 完成批次
```powershell
python -X utf8 $helper verify --project "<项目目录>"
python -X utf8 $helper export --project "<项目目录>" --output "网核候选汇总.csv"
```
verify 只复核已登记文件的哈希和文件存在性；不认证官方来源、覆盖或律师结论。export 复核后输出待人工复核的 CSV，禁止覆盖已有文件。受阻、未查、排除、部分取证仍逐项列示；不可为达进度指标强行标记成功。

## 阻塞截图（可选但推荐）
```powershell
python -X utf8 $helper set --project "<项目目录>" --id T002 --status BLOCKED_CAPTCHA --note "实际看到验证弹窗，等待本人处理" --source "https://实际官方查询页" --at "2026-12-30T16:00:00+08:00" --blocker-png "证据/T002-blocker.png"
```
BLOCKED_* 与 ERROR 可单独登记真实遮挡/登录/验证码截图，不会因此成为候选查询证据。恢复 RUNNING 时原阻塞记录进入 history；verify 同时复核历史证据文件哈希。工作台可以独立显示原始阻塞证据状态。

## 实际官方 HTTP 结果
只有从正常官方入口确实观察到的公开 HTTP 结果页，且仅登记公开证据来源时，才可将真实 `http://...` 地址传给 --source 并附 --public-http-source。它只记录来源和 HTTP_PUBLIC_OBSERVED 标记，不联网、不更改证书/代理/安全设置，不授权向HTTP提交个人/客户敏感信息。普通来源继续要求 HTTPS；不能将 HTTP 改写成实际上不存在的 HTTPS。

官网附件格式：`--original` 允许真实 PDF、DOCX 或 XLSX（基本文件签名及Office内部类型检查）；不执行附件内代码。网页PDF和截图仍分开登记。按需用 `scripts/workpaper.py` 生成可直接打印的候选底稿，含证据链接、完整哈希和状态；任何完整性异常阻止导出。
