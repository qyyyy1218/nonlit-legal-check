# 非诉网核助手 · Nonlit Legal Check
**让现有 AI Agent 帮你把网核表变成可核查、可恢复、可打印的证据底稿。**
面向 IPO、再融资、并购、股权激励及一般公司非诉业务。安装技能后直接委托任务，无需另外打开工作台。

## 下载安装（v0.2.1）
| 宿主 | 安装入口 | 当前方式 |
|---|---|---|
| **DeepSeek Harness** | [市场索引](https://raw.githubusercontent.com/qyyyy1218/nonlit-legal-check/main/marketplace/dsh/index.json) | 添加一次自定义插件索引，随后在市场卡片点击安装 |
| **WorkBuddy** | [直接下载 WorkBuddy ZIP](https://github.com/qyyyy1218/nonlit-legal-check/raw/refs/heads/main/dist/nonlit-webcheck-agent-workbuddy-0.2.1.zip) | 技能 → 添加技能 → 上传技能，选 ZIP 自动导入 |
| **Codex** | [仓库插件市场](.agents/plugins/marketplace.json) | 添加仓库市场，选择插件安装；CLI命令见安装说明 |
| 其他支持 Agent Skills 的宿主 | [通用 ZIP](https://github.com/qyyyy1218/nonlit-legal-check/raw/refs/heads/main/dist/nonlit-webcheck-agent-portable-0.2.1.zip) | 解压并导入 Skill 目录 |
| SkillHub 发布版 | [专版ZIP](https://github.com/qyyyy1218/nonlit-legal-check/raw/refs/heads/main/dist/nonlit-webcheck-agent-skillhub-0.2.1.zip) | 准备好市场所需元数据；待实名提交及审核 |
[详细安装步骤、宿主版本及更新方式](docs/install.md) · [下载包 SHA-256](dist/SHA256SUMS.txt)

0.2.0 既有宿主安装验收：Codex 原生隔离安装、启用及 Skill 识别均通过；DSH 0.4.0-rc.1 隔离 profile 已实测从 GitHub 远端下载安装、官方配置及 Skill Registry 加载，正文哈希匹配；WorkBuddy ZIP 完整性与市场元数据校验通过，尚未覆盖用户已有同名技能进行 GUI 导入。这里提供自建索引与本地导入，官方/社区默认市场另需审核。

**0.2.1 新增：** 中国政府采购网严重违法失信名单操作卡与真实正反例兼容性。Dot + Edge 实测通过企业全称/信用代码查询、详情及明确零结果；完整PDF/PNG取证与三宿主独立站点测试待验证。

## 能做什么
| 功能 | 交付结果 |
|---|---|
| 任务规划与核查清单 | 识别用户 Excel/CSV 的主体、栏目、期间和排除项；确认后形成可执行清单 |
| 官网页面查询 | 按正常访问方式查询公开信息，复用宿主浏览器、Computer Use，必要时可选官方 Playwright MCP |
| 原件取证 | 保存真实查询 PDF、截图及官网 PDF/DOCX/XLSX 附件；保留来源和实际采集时间 |
| PDF 留痕 | 独立带日期、网址、原件哈希和页码的派生副本，不覆盖原件 |
| 断点续跑 | 逐项保存状态，登录、授权、验证码等仅在需要时交接；其他独立项继续 |
| 候选底稿 | 本地候选 CSV 和可打印 HTML，包含状态概览、证据索引、哈希与人工复核栏 |
| 商业数据源 | 可选企查查、天眼查官方账号/API/MCP配置，确认权限及费用后使用 |

## 直接这样用
- “读我给你的企业网核Excel，核对范围后从官方渠道查一遍，保存查询页、截图和官方原件。”
- “核查这家指定上市公司的证监会监管措施、巨潮资讯公告；逐条辨别主体、期间及来源。”
- “继续昨天未完成的网核任务，已有证据不重复，完成后输出候选底稿和待核清单。”

[详细示例和本地体检](references/quickstart.md) · [虚构演示清单](examples/demo-checklist.csv) · [虚构演示底稿](examples/demo-candidate.html)

## 站点覆盖和真实验收
已实测巨潮资讯查询与公告官方PDF、信用中国、工商公示、执行及失信等部分公开交互；已取得4份监管/外汇行政处罚网页PDF（7页），其中一项网页只含附件链接，原DOCX下载403。通过真实浏览器访问不等于全期检索完成。税务、百度有验证码，12309有访问限制；文书网需正常登录。可选的企查查/天眼查官方API尚未验证授权调用。每个宿主、网站、栏目与报告下载分开验收。
[官网站点表](references/sites.md) · [实测兼容性](references/compatibility.md) · [官方商业数据接入](references/data-providers.md) · [证据留痕](references/evidence-pdf.md)

核心台账、候选 HTML 和 CSV 只需 Python 3.11+；PDF 留痕需要可选 pypdf/reportlab。安装后运行 scripts/doctor.py 查看本地能力。原始数据保留在用户指定私有目录；不补造法律事实，不将阻断或零匹配当作查无，候选底稿交由经办律师复核。

## 开发与维护
运行 python -m unittest discover -s tests -v 进行离线回归。运行 python packaging/build_packages.py 生成各宿主包及校验值（不联网、不获取任何客户记录）。旧 Windows 桌面工作台保留于 [legacy-workbench](https://github.com/qyyyy1218/nonlit-legal-check/tree/legacy-workbench)。本项目许可证 [Apache-2.0](LICENSE) · [安全说明](SECURITY.md)。
