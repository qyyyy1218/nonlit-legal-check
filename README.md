# 非诉网核 Skill · Nonlit Legal Check

面向资本市场及公司非诉业务的 **Agent 原生网络核查 Skill**。由已有 AI Agent（例如 Codex、DeepSeek Harness 或 WorkBuddy）使用宿主实际提供的浏览器自动化或 Computer Use 查询官网；本地小工具管理状态、证据与候选清单。无需单独部署网站、工作台或模型网关。

## 快速安装
下载或克隆本仓库，将包含 `SKILL.md`、`references/` 和 `scripts/` 的目录命名为 `nonlit-webcheck-agent`，安装到宿主的 Skill 目录。Windows 默认目录示例（不同版本请核对宿主设置）：

| 宿主 | 用户 Skill 目录 |
|---|---|
| Codex | `%USERPROFILE%\.codex\skills\nonlit-webcheck-agent` |
| DeepSeek Harness | `%USERPROFILE%\.dsh\skills\nonlit-webcheck-agent` |
| WorkBuddy | `%USERPROFILE%\.workbuddy\skills\nonlit-webcheck-agent` |

重新加载 Skill 或新建会话。交给 Agent 已确认的网核清单与项目目录，直接用自然语言提出核查需求；不需要复制一段复杂提示词或使用额外工作台。Python 3.11+ 仅用于本地状态工具，标准库即可运行。宿主必须实际具备可授权的浏览器或桌面操作能力，没有该能力时不会自动取得。

## 工作方式
1. 经办人确认主体、曾用名、栏目、期间及范围，按 [任务协议](references/ledger.md) 形成可执行清单；
2. Agent 采用正常入口查询，遇登录、验证码、实名/企业授权时记录停机、请本人处理，其他独立项继续；
3. 实际浏览器结果留存原始 PDF、截图、来源及采集时间，不篡改原件；缺项、未查与受限明确分开；
4. 本地进度记录支持断点恢复、状态筛选、文件 SHA-256 完整性核验和候选 CSV 导出。所有结论待经办律师核证。

[站点参考与交接](references/sites.md) · [执行 Skill](SKILL.md) · [本地状态工具](scripts/ledger.py) · [可选既有V2审计链](references/v2.md)

## 已验证与边界
- 已在本机通过用户授权的 Edge 浏览器，以无客户关联的公开演练对象进行限定期间公告查询：页面显示17条、成功取得首条公告5页PDF，核对主体与主题；查询页PDF/截图未留存，因此标为部分证据。
- 本地状态工具有合成场景回归测试，包括登录/验证码阻塞后独立任务继续、路径越界和证据缺项、状态锁定、哈希验证、阻塞截图与恢复、CSV导出和不覆盖。运行 `python -m unittest discover -s tests -v`。
- 三个宿主的 Skill 目录安装已校验。Codex 实际使用 Playwright 独立浏览器访问5个官站，保存5张真实截图：信用中国出现实际验证码；执行网报告安全验证但截图仅展示输入表单，需进一步核实；公示系统/裁判文书仅到入口，证监会仅检索到历史结果。均未形成完整查验。第二轮又实测四项：执行网经公开企业识别字段正常提交后真实弹出滑块；公示系统首次返回521；文书网提交后跳转登录；知识产权局公开专利公告页面出现申请人匹配记录，期间和分页待核，实测官方 HTTP 来源已补充显式标记。四份截图纳入真实哈希检查。DSH/WorkBuddy 真实 Computer Use 与完整网站覆盖仍待验收。验证码与登录由用户正常完成；不绕过访问限制，不将零候选、限流或受限当作查无。
- 不包含客户资料、第三方付费产品内容、API密钥或任何网页登录凭据。

## 历史桌面软件
旧 Windows 工作台保留在 [legacy-workbench](https://github.com/qyyyy1218/nonlit-legal-check/tree/legacy-workbench) 及 [v0.1.0a13 发布记录](https://github.com/qyyyy1218/nonlit-legal-check/releases/tag/v0.1.0a13)，新用户优先使用本 Skill。

[Apache-2.0](LICENSE) · [安全说明](SECURITY.md)
