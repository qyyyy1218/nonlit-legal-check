# 非诉网核助手 · a4-dot 本地授权与证据联动候选

**当前可以用：**离线导入 Excel/CSV 生成事项；审核通过后分站排队；登录/验证码/法人授权中断时保留事项和断点，生成独立本机交接页；由本人在官网完成认证，交还原事项；从审批记录预建预期主体/类别/期间/站点，复核证据清单和文件摘要，复制至本机项目，登记到工作底稿，保持待人工复核。不会自动填写密码、验证码，或读取浏览器会话和 Cookie；不绕过403/521/限流。不把任何阶段视为全站查无或律师结论。

## 先体验一遍（合成演练，不联网）
从候选解压目录执行。需要 Python 3.11+，新的项目目录必须不存在。

    python -B -X utf8 -m lztcore bridge demo-start demo-project

输出 run 和 local_page。自己在浏览器打开这个本地 HTML，点“模拟本人完成认证（离线）”，勾选确认并点“明确交还此项”。只把显示的一次性交接串输入下一命令的标准输入（不是网站验证码，不要在命令行或聊天里粘贴）。RUN 替换为输出的运行 ID：

    python -B -X utf8 -m lztcore bridge resume demo-project RUN --origin https://office.example --confirm
    python -B -X utf8 -m lztcore bridge demo-evidence demo-project RUN

第二条仅生成两份虚构、带合成标记的证据和清单，输出 result 路径。不会访问任何站点。RESULT 替换为其输出路径：

    python -B -X utf8 -m lztcore bridge accept demo-project RUN "RESULT" --confirm
    python -B -X utf8 -m lztcore queue list demo-project
    python -B -X utf8 -m lztcore workflow export demo-project final-report

查看 final-report/workpaper.md 和 evidence.csv，显示未核及待人工复核。已登记合成原件及清单在项目自己的 _handoffs/RUN/evidence/。交接串、项目库、日志和证据属于本机临时项目数据，不可分享或发布。

## 实际项目：分站审核和本机交接
1. 用 workflow import 导入 WORKFLOW.md 约定的两张表；使用 workflow approve 确认主体、期间、适用规则。
2. bridge sites 查看18条栏目目录，不是18个独立实测网站；所有 auto_run=false。先人工确认官方入口、项目授权、网站访问状态。已拒站点不要重试；同域不同别名暂停从严。历史观察不是此候选的现场证据。
3. queue add P M01 SITE、queue claim P SITE M01 后保存 claim ID。queue checkpoint P SITE CLAIM opened 表示本人正常打开。若真正遇到登录/验证码/法人认证，使用 queue pause P SITE CLAIM login|captcha|authority，独立站仍可处理。未提交才可再次提交；提交过只能找回原请求。申领等待生成的报告，使用 queue pause ... pending_generation 保留 submitted 断点，待报告生成再人工 resume；不能重复申请。
4. bridge prepare P SITE M01 "核查类别" --consent --entity-identifier "独立核对的18位统一社会信用代码" --identity-source official_register。真实企业从已审核资料或官方登记提供统一代码，来源可选 business_license、official_register、reviewed_project_record。不会存实际个人证件号；自然人仅名字匹配，须人工确认身份。只有目录中非既拒且认证场景匹配的路由可生成交接。HOLD_CORPORATE 需要法人授权而非普通账户。
5. 打开本机交接页，核主体、任务、正式入口，链接只导航到已核的官方 URL；在原网站本人完成认证；若拒绝、限流、无授权，停止，保留待核。本地页不接收账号或网站验证码。点击交还，bridge resume P RUN --origin "https://核准精确域名" --confirm，通过标准输入本地一次性交接串。只表示人工确认交还，不是网络认证成功的独立证明；仍要在真实结果中核对企业代码、主体、范围及权限。
6. 重新 queue claim P SITE M01，继续保存的断点（已提交时禁止再次提交）。本人在正常站点的同一次查询中保存证据，生成 result.json（格式见 PROOF.md）。不可根据结果倒推 expected；prepare 已创建 expected.json，包括独立审核统一代码。企业行新增 entity_identifier，必须与预期完全相同。不能取得原始代码或范围时留人工复核；不得补造。网页初始空白、错误页、验证码、限流、局部分页不得标为零命中。
7. bridge accept P RUN RESULT --confirm 由本人核对原件、实际查询条件及权限后执行。要求当前审批版本、同任务返回、相同域、同意、正确实体标识、日期区间、类别、分页、摘要；PDF/PNG 仅做头尾基本检查，扫描PDF/OCR、页数、可读性、报告名称、期间领域、原件真实性、查询覆盖均需人工确认。原始清单只标决定日期不得当执行完毕日期。代码仅验证用户所提供字段一致，不进行原件解析。成功登记文件及清单，复制原件至项目，队列标已交还待复核。0 不代表真实登录、查无或完成法律核查。

相同 pause 不允许两个并存交接；可 bridge cancel P RUN 作废等待中交接，不解除站点暂停。到期/取消后重新 prepare。登记事务内部原件清单一起写入；跨队列及工作流库并非单事务，checkpoint 失败可在同一授权运行中重执行 accept，登记内容相同且属于同一 run 时幂等。已存原件不可覆盖，内容变更需人工复核。

## 边界
- bridge 是本机串联器；queue/handoff/proof 是低层离线工具，直接调用不等于整个授权链已通过。
- 没安装浏览器插件、自动抓页、自动识别验证码、网站登录态探测、表单自动填写、在线报告下载、真实政府/商业接口自动适配或凭据保管。不凭本地 HTML 或地址栏声明证明网络认证。
- 网页入口、权限、报告种类资料见 site_catalog.json。无锡专项46领域需授权企业申领，上海专用41领域需法人一证通或电子营业执照/委托授权；信用中国普通报告不同，不能替代专项证明。江苏省专项申请后生成等待的状态已支持，但未实际申领。
- 本地可信单一操作者，非防篡改档案系统，不支持同步盘/网络盘或多进程并行操作 bridge；数据库、项目目录、本机交接页应保护，不得上传真实客户资料或凭据。原始证据另行独立留档。权限不足不得绕过。
- 混合项目、日期/数值型 Excel 单元格、MCP实际连接、多站自动执行、其他操作系统和项目生产真实数据均未验收。

