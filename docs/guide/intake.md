# 非诉网核助手｜证据录入（本地操作）
**用途：用户在官网正常登录、人工完成该次查询并下载/打印 PDF 后，直接选取本机原件，填少量实际查询与结果元数据，得到与当前桥接校验兼容的 result.json。** 只处理本地文件；不读取、保存或发送账号、密码、验证码、Cookie，不自行登录、请求网络或提交查询。它不是自动采集器，也不能证明政府官网来源或律师结论。

## 启动方式
本模块已集成于当前本地工作台，无需复制模块或修改程序。在解压后的源码目录（含 pyproject.toml）运行：
    python -B -X utf8 -m lztcore intake gui "PROJECT" RUN

PROJECT = 已批准并已生成交接的本地项目，RUN = bridge prepare 或 bridge demo-start 输出的运行 ID。使用 GUI 不需要用户自己写 JSON。GUI 只在用户明确启动后打开，读取已批准 expected.json + bridge hash + 当前任务状态；不启动后台 HTTP 服务，不占用其他浏览器。也可在桌面工作台选择当前已批准运行后打开证据录入。

## 正常取得本次证据
1. 先按 BRIDGE.md 由本人正常完成官方认证、交还当前项目任务、重新 queue claim 并 checkpoint submitted。在实际结果页面确认查询信息、页号/条数、来源，正常下载或打印 PDF/截图 PNG。
2. 启动 intake GUI。顶部预期只读，实际查询条件及页面返回主体需用户独立填写；不要复制预期冒充实际值。选择真实状态；对于有结果或明确零条，输入实际页面查询全称、类别、期间、企业代码（如适用）、查询显示日期口径、总条数、每页条数、总页数。不能确认实际范围一致时，不要选择匹配；改用未知或人工关联材料。
3. 每个网站结果页填写页号、实际 HTTPS 官方路径、看到该页的真实 ISO-8601 时间（带时区，例 2025-06-30T12:00:00+08:00）；路径如有查询令牌/个人信息，不能直接保存到这个字段。只用已经核对、无查询字符串的正式路径；若无法证明，不补造，转待复核。网页截图/打印材料应保留实际条件（不包括凭据、验证码和个人身份号）。
4. 结果每行使用 Tab 分隔：官方可见文号/记录 ID、实际返回主体全称、类别、显示日期 YYYY-MM-DD、统一社会信用代码（仅企业适用字段）。可以直接从 Excel 粘贴。程序将显示文号映射为稳定 ASCII ID，原文号仅保留在本地 sidecar。禁止将个人身份证号作为记录 ID。不自动推断执行完毕日。每个网站结果页选择 1–8 份 PDF 或 PNG；点击“添加本页”。按顺序从第1页开始；如果选择只覆盖前缀的部分页，输出为 review，不能假装全量。
5. 点击确认并生成，得到 PROJECT/_handoffs/RUN/intake-随机ID/result.json。旁边有 intake-review.json（人员记录的实际查询、原文号、文件检查、老文件警示、人工复核提示）；原件复制为规范化文件名，不修改源文件。程序不推进队列，也不登记材料。
6. 可独立校验本地附件仍未变：
    python -B -X utf8 -m lztcore intake check PROJECT RUN intake-名称
   之后若当前 proof 完整且人工确认原始文件/实际主体/范围/授权，按原 bridge 入口操作：
    python -B -X utf8 -m lztcore bridge accept PROJECT RUN "完整result.json路径" --confirm
   完成只表示入本地待复核工作底稿。sidecar 是人工录入旁证，不是政府原件；当前 bridge accept 对同次绑定且校验一致的 sidecar 一并归档，不改变材料未核性质。原 intake 目录仍应保护留存；不得将 sidecar 冒充官网源附件或无关分享。这是本地受信任单操作者工作流，不是不可篡改档案库。

## 旧原件/范围不足、异常页
- 已合法下载但早于本次交还，或者下载时间/实际查询范围未核实：选“已有合法原件或范围不足（仅关联待复核）”，选文件，填人工关联理由，若独立知道正式来源路径和取得时间可填写，否则留空。只输出 unknown，保留 SHA、文件检查及当前批准任务绑定；即使本次 handoff WAITING 也允许关联旧档，但不会交还认证、不会变成当前新查询证据。
- 正常模式发现旧/时间不符文件默认拒绝；显式允许旧原件后保留本地内容，但整个清单为 unknown 待核，不可混充本次新结果。
- 登录 / 验证码 / 法人授权 / 限流 / 拒绝 / 错误 / 未知 / 等待报告生成各有独立状态。只生成 binding/state，proof 回 review；不将初始空白、打印失败或扫描无文本当零条，也不重复申领。零条必须在实际提交查询后人工确认并提供保存的结果材料。
- 本次文件需已完成下载/打印。检查文件普通本机路径、非符号链接/重解析点/硬链接/网络路径、源文件时间不早于回交和该页捕获（允许约1秒时间粒度）、暂时稳定、读写过程属性一致、SHA 副本一致、跨页文件哈希和记录 ID 不重复、页面顺序和数量、实际主体/代码/类别/日期匹配。仍不能自动证明真正捕获时刻/下载结束/文件与页面语义一致；操作者负责确认。
- PDF 检查文件头/尾；**本机已有 pypdf 时**隔离子进程读取物理页数和嵌入文本有无，30秒内截止（单件设置25秒；不下载依赖），超限300物理页/解析错误/加密/解析器不可用等进入待复核。无嵌入文本仅提示可能是扫描件，既不是 OCR，也不是无内容、查无或零条。如果可读文字存在，记录布尔字符串匹配提示，不返回/记录原文；命中或未命中皆不能证明页面正确错误。PNG 检查文件签名、IHDR、IDAT/IEND、CRC 和合理尺寸，不判断图像视觉含义。物理PDF页数不同于网站结果分页。
- 出现不完整、错域、错主体、重复、路径不合规等拒绝。若已经创建候选目录但中途失败，保留候选现场并缺少有效 result.json（可能有 intake-incomplete.json），不要传给 bridge；更正后用新目录录入。不会覆盖旧结果或删源文件。

## CLI 高级接口（可复现/程序调用）
    python -B -X utf8 -m lztcore intake build PROJECT RUN FORM.json intake-manual01
    python -B -X utf8 -m lztcore intake check PROJECT RUN intake-manual01

FORM.json 是本机私有的输入表（GUI 不需要该文件），仅使用以下字段。示例为合成数据，实际需使用该任务的独立批准期/真实页面条件，不能从结果生成 expected：
    {
      "state":"results","confirm":true,"allow_prior":false,
      "query":{"name":"虚构甲发行人","category":"行政处罚","start_date":"2024-01-01",
        "end_date":"2025-12-31","date_basis":"decision","scope_confirmed":true,
        "entity_identifier":"DEMO-I01"},
      "total":1,"page_size":10,"page_count":1,"zero_confirm":false,
      "pages":[{"number":1,"url":"https://office.example/results",
        "captured_at":"2026-12-27T12:30:00+08:00",
        "records":[{"record_key":"虚构决字〔2025〕1号","name":"虚构甲发行人","category":"行政处罚",
          "date":"2025-01-01","entity_identifier":"DEMO-I01"}],
        "files":["C:/Local-private/synthetic.pdf"]}]
    }
若 expected 没有 entity_identifier，query 和每行均不填写该字段；实际自然人身份依然必须人工核对，不存个人证件。时间必须填写实际已发生、符合该次回交时间的时间。date_basis 只能 decision / publication / other_displayed。
阻断状态例：{"state":"captcha","confirm":true}；未知/未核状态不会生成 zero。
旧档例：{"state":"prior_review","confirm":true,"source_url":"","captured_at":"","reason":"合法已取得原件，仅人工核对","files":["C:/Local-private/existing.pdf"]}。可填独立核对的来源、捕获时间；未知留空。
退出码 0 = 生成结构匹配、仍待人工复核；3 = review（零、部分、阻断、旧档、解析不可用等）；2 = 输入/绑定/文件无效；没有任何法律结论，所有输出 verified=false。

## 测试
Windows 本机需按需准备既有 Python/Tk 与 PDF、图像依赖；测试使用 reportlab/Pillow/pypdf，不从测试自动下载安装。由源码目录运行：
    python -B -X utf8 -m unittest discover -s tests -p test_intake.py -v

测试仅在临时目录创建合成项目、文本 PDF 与无嵌入文本的合成 PDF，实际执行桥接/队列/录入/验收 CLI。不触碰真实客户、账号或网站。

## 中文 PDF 提示
保留隔离解释器，PDF解析子进程显式UTF-8，避免Windows默认GBK解码UTF-8输入造成中文名称/文号提示假阴性。合成中文原件文本正确主体与错误主体已实测区分；正确名称/代码/文号机械出现不等于法律主体或官方原始字节证明。旧版已保存清单不覆盖；若历史检查结果因编码修复与当前机械提示不一致，保留旧档待独立复核并按明确新审核/候选流程处理，不直接推进原状态。
