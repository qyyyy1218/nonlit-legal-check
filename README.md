# 非诉网核 Skill · Nonlit Legal Check
面向资本市场、公司非诉业务的 **Agent 原生网络核查 Skill**。由 Codex、DeepSeek Harness、WorkBuddy 等宿主使用实际可用且获授权的浏览器/Computer Use 查询官网；本地工具负责台账、证据完整性与候选清单。无需独立部署工作台或模型网关。

## 下载安装
克隆本仓库或下载 ZIP，将包含 `SKILL.md`、`references/`、`scripts/` 及可选 `integrations/` 的整个目录命名为 `nonlit-webcheck-agent`，安装到宿主实际 Skill 目录（下列为 Windows 示例，版本不同请核对设置）。

| 宿主 | 用户 Skill 目录 |
|---|---|
| Codex | `%USERPROFILE%\.codex\skills\nonlit-webcheck-agent` |
| DeepSeek Harness | `%USERPROFILE%\.dsh\skills\nonlit-webcheck-agent` |
| WorkBuddy | `%USERPROFILE%\.workbuddy\skills\nonlit-webcheck-agent` |

重新加载 Skill 或启动会话，提供已确认网核清单、查询期间和私有项目目录即可自然语言下达任务。无需复制复杂提示词。台账程序使用 Python 3.11+ 标准库；自动加日期留痕的可选 PDF 工具使用 `pypdf`、`reportlab`。宿主没有可用浏览器时不会自动取得能力。

## 使用方式
1. 确认主体、曾用名、角色、具体栏目、起止期间与授权，形成[任务清单](references/ledger.md)。
2. 优先宿主原生浏览器；必要时使用[官方 Playwright MCP 可选组件](integrations/playwright-mcp/README.md)。默认复用同一浏览器窗口内一个测试标签。
3. 正常可见的验证仅在宿主支持并取得所需批准时操作；登录、实名、受限或验证无法完成时明确记录阻断和本人续跑步骤。独立项继续，不把“验证码通过”当成“查询成功”。
4. 阅读真实结果、归属、分页和期间；回收网页 PDF、截图、官方附件与带时区采集时间。原始证据不改，另生成[带时间及源网址留痕副本](references/evidence-pdf.md)（明确为派生件）。商业报告生成提示不等于下载成功。
5. 台账支持断点恢复、状态筛选、SHA-256 完整性检查和候选 CSV 出表。律师复核前不形成最终查验结论。

## 站点与扩展
- [官网站点操作卡](references/sites.md) · [真实站点兼容记录](references/compatibility.md) · [正常可见交互与人工交接](references/visual-interaction.md)
- [企查查 / 天眼查官方数据源](references/data-providers.md)：可选合法账号授权或 API/MCP；请在平台安全配置中授权，查询维度及费用由用户确认。聚合数据是线索，须回到官方原始来源。
- [执行 Skill](SKILL.md) · [状态工具](scripts/ledger.py) · [可选既有 V2 审计链](references/v2.md)

## 实测情况
- 公开查询：巨潮资讯公告列表与官方 PDF，执行/失信查询及部分信用、工商公开页面的真实交互；部分站点的结果、全期覆盖或报告原件仍未取得。
- 官方 Playwright MCP 0.0.87：本机隔离 Edge 实测导航、输入、点击、官方网页 PDF；四个公开监管/处罚详情网页共7页原始网页PDF。最新三份5页派生留痕副本逐页核对时间、URL、哈希及视觉布局，原文件哈希不变；一个广东官方 DOCX 附件403，没有把列表页当作正文。
- 税务、百度等查询触发验证码，12309 后续访问返回405；具体限制见兼容记录。DSH / WorkBuddy 的 Skill 安装校验通过，但三宿主原生完整站点流程仍分别待验。
- 离线回归：`python -m unittest discover -s tests -v`。PDF 相关用例在安装可选依赖后运行；无依赖则明确跳过。真实站点不作为自动化 CI 的依赖。

**数据边界：** 不包含客户清单、私人报告、真实账号、凭据、验证码或浏览器配置；不绕过访问限制、不将空页面、阻断、同名或零候选判为查无。

## 历史桌面软件
旧 Windows 工具保留于 [legacy-workbench](https://github.com/qyyyy1218/nonlit-legal-check/tree/legacy-workbench) 与 [v0.1.0a13](https://github.com/qyyyy1218/nonlit-legal-check/releases/tag/v0.1.0a13)。新用户优先选择本 Skill。

[Apache-2.0](LICENSE) · [安全说明](SECURITY.md)
