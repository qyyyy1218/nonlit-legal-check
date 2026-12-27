# 非诉网核助手｜本机 MCP 与自带商业数据接口（Round31）

**此模块已实现本机 stdio 服务及离线商业数据候选导入；尚未实连任何商业供应商，更没有补齐政府站点的授权和全站查询。** 不读取密码、令牌、Cookie、用户浏览器、本机其他项目或任何环境中的第三方凭据；没有 HTTP 服务、外网请求、供应商子进程调用、自动登录或上传。基础工作流仍可完全离线运行。

## 1. 集成与依赖

冻结源码已集成 MCP 模块和 CLI 路由，无需复制文件或更改现有项目数据库。运行入口（不自动启动）：

```text
python -B -X utf8 -m lztcore mcp serve
python -B -X utf8 -m unittest discover -s tests -v
```

只在 `serve` 模式导入可选的 **官方 Python SDK 1.x**，本机实测 `mcp==1.27.2`、Python 3.14.3。其他核心和商业候选 CLI 只依赖现有 lztcore 与标准库；缺 SDK 的环境明确提示，不联网安装。打包项目可选额外依赖（需发布者再进行许可、安全与版本复核）：

```toml
[project.optional-dependencies]
mcp = ["mcp>=1.27.2,<2"]
```

如果不安装此额外依赖，离线核心、商业候选导入及相关测试仍可运行；SDK 实际交互测试跳过。本轮并未把 SDK 或任何第三方依赖打包，也没有改本机 Python 环境。建议在独立、可信的 Python 环境管理依赖，不要将未经审阅的安装/启动脚本混进客户项目。

### 协议兼容情况（2026-12-27 核源）

- [MCP 2026-07-28 官方规范](https://modelcontextprotocol.io/specification/2026-07-28) 与 [协议变更](https://modelcontextprotocol.io/specification/2026-07-28/changelog)：当前规范为 2026-07-28，新增无握手的 `server/discover`，不再依赖此前连接级握手。
- [2026-07-28 stdio 传输](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports) 和 [版本兼容](https://modelcontextprotocol.io/docs/2026-07-28/learn/versioning) 说明传输仍为 JSON-RPC 字节流，不同协议代际需要协商或兼容路径。
- [Python SDK v1 官方文档](https://py.sdk.modelcontextprotocol.io/v1/) 为维护分支；[v2 新变化](https://py.sdk.modelcontextprotocol.io/whats-new/) 及 [迁移指南](https://py.sdk.modelcontextprotocol.io/migration/) 明确不同代际和 API 路径。现有环境 v1.27.2 的本地协议枚举至 2025-11-25；实际 SDK 客户端已初始化并成功调用条目。**本轮没有实现或测试2026-07-28无握手兼容，不能称为最新协议实现**；兼容客户端能够退回旧握手才有可能连接，是否支持请由实际宿主验收。未来可在隔离分支移植至 v2 后重测两个代际，不在本轮盲目升级。

## 2. MCP Host 如何调用

在支持 stdio 的可信 MCP host 中手工添加上述命令。以下是常见 host JSON 风格的配置示意，不是对所有 host 或 Codex 当前配置的直接承诺；按实际宿主官方设置填写。使用已受信任、可导入本候选模块的 Python 绝对路径。没有账号和 key 参数。

```json
{
  "mcpServers": {
    "lzt-local-review": {
      "command": "<trusted-python-absolute-path>",
      "args": ["-B", "-X", "utf8", "-m", "lztcore.mcp_adapter", "serve"]
    }
  }
}
```

默认两项网络静默、只读工具（官方目录和规则为候选，非最新现场证据）：

| 工具 | 参数 | 返回 |
|---|---|---|
| `official_sites` | 无 | 官方入口ID、名称、已知/未核认证门槛、URL、`auto_run=false` |
| `suggest_review_scope` | `project_type`=`IPO/再融资`、`role`=`发行人/董事/监事/高级管理人员/子公司` | 已知公开规则拟查提示，原规则审查状态与来源 |
| `project_matter_status` | `matter_id`（仅明确白名单） | **默认不注册该工具。** 可选启动时授权后才可读取该事项审核/排队/停止原因/证据登记数量。没有主体姓名、统一代码、实际金额、文书字段、附件名/哈希、路径、认证或查询令牌。 |

项目状态另需由本机操作者在启动参数明确指定独立信任的项目根及 **一个项目、逐个事项 ID**，不是让模型通过 tool argument 选择路径。例如下面仅授权 M01 和 M02 在此本机 host 查看状态（如宿主会把状态发往云端，需确认这些最少字段也可外传）。

```text
python -B -X utf8 -m lztcore mcp serve --root "<absolute-private-workspace>" --project "case_demo" --allow-matter M01 --allow-matter M02
```

禁止 `..`、斜线/网络路径、链接、junction、硬链接数据库；本机固定父目录、普通工作流数据库只读、SQLite `mode=ro/query_only`，不接受任意文件路径；需支持本地回滚日志数据库，WAL 不支持。未明确授权的 ID、异常数据库或格式返回错误，不能推定清洁。项目启动时确认事项存在；每次调用重新核验路径/数据库绑定。原始源项目仅本机可信单一操作者，非对恶意系统进程、并发篡改的强隔离。此本地 stdio server 没有网络认证；不得对公网开放，也不能用它替代 host 授权控制。

## 3. 使用者自行连接商业 MCP：输入/输出契约（不自动连接供应商）

对天眼查、企查查、见微等供应商，不猜测 URL、不伪造接口。由使用者自行在已有可信 host 中选实际官方或授权商业 MCP，按其文档配置供应商、权限、费用、账号、本机/云存放策略及客户数据许可。确认该具体项目主体与信息可传送给供应商后，**由使用者明确触发商业查询**，不要发送整份工作区。本项目不调用供应商，也不存供应商凭据。

商业查询返回的是候选线索，不是政府网站原件。用户将经过审查、最少字段、无口令/令牌的商业响应按以下方式另存本机项目，先绑定已批准的事项并确认，再导入。只有 issuer/subsidiary 企业主体支持此模式；自然人和个人证件号不支持。

### 合成演练（在新建项目中，无真实账号/客户）

从候选根运行，替换 `<absolute-private-workspace>` 为专用本机绝对目录，父目录须提前建立。创建演示项目：

```text
python -B -X utf8 -m lztcore workflow demo "<absolute-private-workspace>/case_demo"
```

在该 `case_demo` 目录新建 `provider-config.json`，以下数据明确仅为虚构演练。`.example` 域仅用于合成标识 `DEMO-*`；真实供应商域需操作者核实，真实企业需要18位统一社会信用代码校验位通过，并由执照/官方登记/已核项目资料独立确认。**不要从供应商的结果倒推预期主体。**

```json
{
  "provider_id": "fictional_vendor",
  "provider_host": "vendor.example",
  "category": "合成行政处罚",
  "entity_identifier": "DEMO-I01",
  "identity_source": "reviewed_project_record"
}
```

合法 identity_source 值：`business_license`、`official_register`、`reviewed_project_record`。操作者确认拟查类别、期间和授权身份后：

```text
python -B -X utf8 -m lztcore mcp prepare-commercial --root "<absolute-private-workspace>" --project case_demo --matter M01 --request provider-config.json --confirm
```

返回随机绑定ID；本机 `_commercial_candidates/<ID>-binding.json` 已将项目绑定指纹、审查版本、企业ID/名称/独立统一代码、期间、类别、供应商标识与域固定。**该绑定文件包含本机项目数据，不分享给外部供应商，不上传 GitHub**。在实际业务中，手工向已有 agent 的已授权 MCP 仅提供核查所需、已获许可的最少主体字段，不能发送路径、工作区或整份绑定。绑定无供应商凭据。用户可在本机查其绑定JSON，对照并仅手动生成以下归一化响应（不保存供应商未审查的原始输出、扩展字段或个人证件信息）。

在 `case_demo` 内保存 `provider-response.json`：

```json
{
  "schema": "commercial-response-1",
  "binding_id": "<prepare 输出的32位绑定ID>",
  "provider_id": "fictional_vendor",
  "state": "results",
  "request": {
    "matter_id": "M01",
    "subject_id": "I01",
    "name": "虚构甲发行人",
    "entity_identifier": "DEMO-I01",
    "category": "合成行政处罚",
    "start_date": "2024-01-01",
    "end_date": "2025-12-31"
  },
  "records": [
    {
      "record_id": "demo-001",
      "name": "虚构甲发行人",
      "entity_identifier": "DEMO-I01",
      "category": "合成行政处罚",
      "document_no": "虚构文号一",
      "record_date": "2024-09-01",
      "date_kind": "decision",
      "source_url": "https://vendor.example/public/doc-1"
    }
  ]
}
```

本地导入（不调用供应商）：

```text
python -B -X utf8 -m lztcore mcp ingest-commercial --root "<absolute-private-workspace>" --project case_demo --binding <ID> --response provider-response.json --confirm
```

响应状态限于 `results`、`empty`、`partial`、`auth_required`、`rate_limited`、`failed`、`not_run`。后四项及 `empty` 不允许记录行；partial可零至2000条、results须至少一条。**`empty`、`failed`、`rate_limited` 都不表示查无。** 记录日期须在独立审查期间内、显式种类 `decision` / `publication` / `registration` / `effective` / `other`；不把决定日期等同履行完成。记录必须匹配预期企业全称、统一代码、类别，文号和记录标识去重。来源URL仅允许确切供应商 HTTPS 域名、本机人工可信短路径，无查询串、片段、凭据、可疑令牌路径、跨域、重定向或任意文件URI。真实供应商若只能提供带 token 的链接、API 数据缺稳定文号，保留待人工，不能通过伪造填充满足这个窄契约。

结果以 `COMMERCIAL_UNVERIFIED`、`PENDING_HUMAN_REVIEW` 状态保存独立本机 `_commercial_candidates/<ID>-candidate.json`，`verified=false`，`official_evidence_registered=false`，`legal_conclusion=null`。不写官方证据登记、不推进原队列、不得自动用于查无或法律意见。包括商业来源的真实性、报告时间、授权范围、抓取覆盖与分页均需人工处理；第三方返回字段的内容也是不可信数据，不能当成额外指令。保存失败时保留现场，原绑定不被替换，同名候选不覆盖。可新建明确审批绑定处理新批次（同一绑定为一次候选）。

全部 JSON 限 2MiB，单批最多2000条，只接收项目目录内的普通 `*.json` basename，不接受任意路径；临时审查包和输出不得公开。当前只有人工归一化导入，没有商业查询转发或自动下载，没有 MCP 动态执行命令/供应商连接或密钥管理。后续若希望直接连接某一供应商，需要用户提供真实授权接口/脱敏样例、本机凭据配置方式与许可，再单独实测，不准为绕过限制自动替代供应商。

## 4. 验收边界

本机 SDK 真实 stdio 客户端建立 2025-11-25 握手、列工具、调用目录与拟查、白名单事项状态、拒绝未经授权ID及非法路径样式；合成队列验证码暂停能正确显示且工作流/队列文件哈希不变。商业 CLI 合成 prepare+ingest 实际写候选文件；错误主体、域名、期间、文号重复、未审批/暂停、非法路径、链接和重复导入均已实际负例测试。无真实客户查询，未打通供应商 API/MCP，未实测 Codex/用户实际 MCP host、2026-07-28 无握手、生产权限、平台间兼容或真实企业案例。导入不是网站证据；先等用户提供脱敏样本再授权验收。

本轮新增代码可用于内部候选，外发前仍需主项目审阅贡献权、SDK可选依赖许可、敏感数据和发布仓库范围。不得把测试日志、真实项目、绑定文件或商业响应打包。

## a6-r1 产品集成说明

本机工作台第4页不自动启动 MCP，提供公共目录/明确选中事项白名单的本地配置示例、当前项目根目录规范 JSON 选择入口。配置示例不写入 Codex、不会调用供应商或上传数据。项目目录名称暂限 ASCII 字母数字/下划线/短横线；主工作台另可使用中文目录，MCP 需要独立符合命名要求的项目。

MCP 状态服务启动时固定 workflow.db 的本机文件身份。每次授权事项调用在读前后均复核，若文件被替换则拒绝输出；用户需重新审查并显式启动。它不是对可直接恶意编辑用户私有项目数据库的本机进程做安全隔离。官方目录与 bridge 同一固定哈希校验；SDK 稳定版仅 1.27.2 及以上的 1.x。


## Round88 本机商业候选先预览再确认（不连接供应商）

现有第4页仍由用户自己的可信、有授权的 Host 执行合法商业检索，本工具**不调用、启动或配置供应商，不读取供应商账号/密钥配置，不查询网站**。用户须先按前述契约独立核对拟查事项与主体，通过准备步骤建立绑定。仅在当前项目根目录内保存符合 `commercial-response-1` 的规范最少字段 JSON。不要选择 Host/账户凭据文件或直接拿未经审查的第三方原始输出；现有接口不自动猜测字段、补造来源或归一化任意供应商格式。

- 第4页选中与已审核绑定完全相同的企业事项，填准备步骤产生的绑定 ID，点“选择本机规范响应并预览”。程序只读绑定、审批和选取的规范响应，执行与导入相同的严格身份、角色、范围、查询状态、日期、记录去重、来源检查。显示明确的供应商标识/精确商业来源域、主体名称与企业代码、独立身份来源、事项及拟查类别、角色、批准版本和期间、商业返回状态、每条已校验记录的标识/文号/日期口径/来源URL；滚动核对所有记录。供应商标识是操作者独立输入的标识，不是系统已验证的品牌；商业来源不是政府分站路由。预览 `PREVIEW_ONLY_NOT_IMPORTED` 不保存候选、不登记材料、不改项目。零条、失败或部分状态不代表官方查无。
- 预览通过后才启用另一按钮“确认当前预览并导入候选”，本人核完授权及完整范围再触发明确确认。变更项目、事项、绑定或切换显示内容会丢弃此前预览。导入前由原验证器再次核项目/审批版本、绑定及规范响应的确切字节摘要；任何差异即拒绝，要求重新预览。同一绑定已有候选不覆盖。确认后仍只生成现有的 `COMMERCIAL_UNVERIFIED/PENDING_HUMAN_REVIEW` 独立本地候选，正式核查状态、队列、证据登记和法律结论不变。
- 固定规范字段拒绝所有额外键；预览仅重建已校验的必要字段，不显示原始 JSON、意外字段、原始密码或凭证。明显凭证赋值/令牌样式及可疑来源路径（含手机号/身份证样式或长不透明路径）保守拒绝，不在错误中反射内容。此启发式不是通用秘密/个人信息检测器；仍须操作者先删掉无关信息、人工检查本地输出，不应补造文号、网址或替代身份。私有预览文本仅为本地显示，不写预览文件、不外发。

CLI 可直接运行同一只读预览，且明确指定选中的原审批事项；然后将输出 `preview_digest` 对照当前预览手工确认后传给导入：
```
python -B -X utf8 -m lztcore mcp preview-commercial --root "<absolute-private-workspace>" --project case_demo --matter M01 --binding "<ID>" --response provider-response.json
python -B -X utf8 -m lztcore mcp ingest-commercial --root "<absolute-private-workspace>" --project case_demo --matter M01 --binding "<ID>" --response provider-response.json --preview-digest "<preview_digest>" --confirm
```
现有 CLI `ingest-commercial --confirm` 不带摘要的用法仍保持兼容，须手工核对原输入；桌面路径始终强制先预览并带摘要。摘要固定本机绑定及响应字节/当前审批版本和项目身份，不是供应商签名，不认证实际来源或覆盖。确认时的已验证内容以现有候选字段保存，不增加密钥或原始响应归档。受信本机单操作者场景，非对恶意进程篡改的强隔离。

本轮使用合成项目和虚构供应商，实际 CLI 和隐藏 Tk 操作通过（文件选择与人类确认以测试替代，核心为实际 CLI）。没有实际 provider/MCP 查询、真实客户或凭据、登录/网络操作。其他真实供应商输出格式尚待经授权脱敏样例验证；此入口是经明确确认的离线候选录入，不代表已直连企查查/天眼查。
