# 非诉网核助手

面向中国非诉律师的**本地优先网核工作台**。从 Excel 核查名单开始，整理拟查事项、办理记录、原始证据和工作底稿，让网核有条理、能追溯。

[下载 Windows 源码 ZIP](https://github.com/qyyyy1218/nonlit-legal-check/archive/refs/heads/main.zip) · [安装与故障排查](DOWNLOAD.md) · [第一次使用](START-HERE.md) · [Apache-2.0](LICENSE)

> 当前为 **0.1.0a10 源码 Alpha**。Windows 已验收，需 Python 3.11+ 和 Tkinter；暂未提供独立 EXE 安装器。其他系统尚未独立验收。不是全站自动网核工具，不能代替律师复核。

![待我处理：原生 Windows 合成演练界面](docs/demo-handoff.png)

*上述项目及主体均为虚构演练，不访问真实官网。*

## 三步开始

1. **下载并解压**完整 ZIP。无需 Git；找到 `start-local.cmd` 所在的文件夹。
2. **双击启动** `start-local.cmd`。已有适用的 Python/Tkinter 就能进入界面；没安装 Python 或需要 Excel、PDF、Word 功能，看[安装指南](DOWNLOAD.md)。程序不会擅自安装组件或联网。
3. **先演练一次**：首页选择「其他导入方式」→「合成演练（非真实核查）」。再用「新建网核项目」开始实际工作。

## 可以做什么

| 环节 | 功能 |
| --- | --- |
| 建立项目 | 导入发行人、董监高、子公司等名单；Excel 或 CSV 多表映射，确认对象、期间和拟查范围。 |
| 管理核查 | 按项目类型整理待核事项；当前 38 条拟查建议均待项目确认，18 项站点目录均禁止自动执行。 |
| 待我处理 | 遇到账号、验证码、法人授权等，提示本人在正规官网处理；材料缺失、受限或未核时继续保留待办。 |
| 证据归档 | 记录官方 PDF、网页打印、PNG、来源及主体；核对实际材料的嵌入文本、文件完整性与登记一致性。 |
| 底稿与台账 | 导出 Markdown、CSV；安装选配依赖后，可导出 Word、Excel、通用四表及证据卷宗。 |

**工作方式：** 建立项目 → 审核拟查事项 → 完成官网办理 → 登记及复核实际证据 → 导出底稿。

提供 IPO、再融资、重大资产重组、可转债、股权激励、上市公司收购及持续督导的限定项目范围。具体角色、板块及证据接受条件见[来源与范围](SOURCES.md)、[重组](SCOPE-RESTRUCTURING.md)、[可转债及股权激励](SCOPE-NEW-CONTEXTS.md)、[收购及持续督导](SCOPE-ACQUISITION-SUPERVISION.md)。未命中建议并不代表无需核查。

## 为什么本地优先

**法律尽调资料不应默认上传到陌生服务器。** 项目和证据默认留在本机；核心可以离线运行，不读取浏览器密码、Cookie、会话或 API 密钥，不自动登录、联网、上传或购买数据。真实项目请另存于独立私有目录，不放进程序目录或 GitHub。

本人依法打开官网或主动接入自己的 MCP 后，相关请求可能发往相应第三方；请核对供应商授权、费用和数据处理政策。商业线索不等于官方证据。配置说明见 [MCP](MCP.md)、[浏览器扩展](extensions/browser-capture/README.md)。

## 使用边界

- 不破解验证码、代办登录或绕过企业授权。网站提示认证时本人办理，完成后登记实际来源。
- 空列表、登录失败、受限、部分页面和无可读取文字的扫描件都不能视为“查无”；不自动出具合规结论或法律意见。
- 公开核心不含 OCR、高级打印审阅、局部覆盖审阅及私人历史模板。普通原 PDF/PNG、本人保存的网页打印、嵌入文本检查及通用四表仍可使用。
- 现有验收采用合成项目、Windows 桌面操作及有限公开原件，不代表所有官网、真实批量客户项目或全部操作系统已验证。

## 更多文档

- [首次使用](START-HERE.md) / [下载、环境与故障排查](DOWNLOAD.md)
- [多表导入](CASE-IMPORT.md) / [批次复核](BATCH-REVIEW.md) / [人工办理交接](BRIDGE.md)
- [原件检查](TECHNICAL-REVIEW.md) / [单篇公开材料](MANUAL-PUBLIC.md) / [四表映射](PROJECT-MAPPING.md) / [Word、Excel 底稿](OFFICE-EXPORT.md)
- [站点指引](ROUTE-HELP.md) / [限定零条观察](PUBLIC-ZERO.md) / [MCP](MCP.md)

## 许可证与贡献

[Apache License 2.0](LICENSE) · [归属声明](NOTICE) · [第三方许可说明](THIRD_PARTY_NOTICES.md) · [贡献指南](CONTRIBUTING.md) · [安全报告](SECURITY.md) · [权属与发布边界](RIGHTS.md)

本项目不代表任何监管机构、法院或第三方服务商，不构成法律意见。名称及第三方权利尚未完成全面正式核查，许可证仅覆盖维护者有权许可的项目内容。
