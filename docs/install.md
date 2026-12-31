# 安装指引
## WorkBuddy（优先）
下载 [WorkBuddy 安装包](../dist/nonlit-webcheck-agent-workbuddy-0.2.1.zip)，不要先解压。WorkBuddy → 专家·技能·连接器 → 技能 → 添加技能 → 上传技能 → 选择ZIP并按页面确认。客户端支持自动导入。若同名技能已存在，先用宿主导出/备份旧版本或按宿主的明确更新提示操作，避免盲目覆盖。
官方文档：[技能市场和本地导入](https://wb.tencentbuddy.com/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)。
此ZIP包含开发平台要求的名称、双语说明、版本、作者及示例；官方市场入驻需要开发者实名与审核：[开放平台技能上架](https://open.workbuddy.cn/docs/skill)。亦提供 [SkillHub 专版包](../dist/nonlit-webcheck-agent-skillhub-0.2.1.zip)，官方 [SkillHub 发布流程](https://skillhub.cn/tutorials) 要求实名认证与复核；审核未通过前不能宣称已上架。

## DeepSeek Harness（优先）
打开 插件 → 实验性插件 → 自定义插件索引 → 发现 → 添加索引源：
https://raw.githubusercontent.com/qyyyy1218/nonlit-legal-check/main/marketplace/dsh/index.json
刷新并选择“非诉网核助手”插件，点击安装并确认。它使用已安装的官方文件系统 Skill provider，单独注册本技能目录，不覆盖默认提供方，不自动装模型、浏览器或密钥。当前 marketplace 版本只声明 DSH 0.4.0-rc.1。索引指向单独的根级发行分支固定提交（避免 Windows 命令包装器截断 Git 子路径参数）。亦提供 [DSH npm 格式 TGZ](../dist/dsh-nonlit-legal-check-0.2.1.tgz) 供宿主公开支持的本地包安装途径使用；原生索引只接受 Git 或 npm 源。安装后确认技能已加载；如果旧版没有索引入口，请按官方升级说明或下载 portable ZIP，解压将同名目录放入宿主实际技能目录。[官方插件市场](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/plugin-market.zh.md)
自建索引不等于官方默认市场收录；社区平台是否收录取决于其维护者。

## Codex（可选）
在支持插件市场命令的 Codex CLI 中添加市场并安装插件：
    codex plugin marketplace add qyyyy1218/nonlit-legal-check --ref main
    codex plugin add nonlit-legal-check@nonlit-legal-check-marketplace
也可添加索引后通过桌面插件目录点击安装。此仓库市场是本地插件分发，不是 OpenAI 公共官方商城。插件不自动注册 MCP；优先使用宿主原生工具；公开商城另需开发者审核。[官方打包与市场](https://developers.openai.com/plugins/build/plugins)。

## 安装后
直接输入“用非诉网核助手核验这个已确认清单，保存原始证据并输出候选底稿”。先运行本地体检（python scripts/doctor.py --json）；清单、CSV台账和HTML候选底稿核心只需 Python 3.11+；PDF留痕可选安装 pypdf/reportlab。当前宿主已授权浏览器、正常登录、实际查询结果依站点分别验证。用户无需发送密码、验证码或API密钥。

## 发布与验收说明（2026-12-30）
- Codex 0.180.0-alpha.5.1：隔离 CODEX_HOME 实测添加仓库市场、安装插件、启用并由原生 skills/list 识别；未发模型请求。
- DSH 0.4.0-rc.1：实测官方 patch 解析、独立 provider 及真实 Skill Registry 正文加载、索引和 Git 固定提交地址解析；Windows 旧子路径 CLI 安装因命令参数截断失败，已改用根级发行包。修正后官方原生 CLI 在全新隔离 profile 真实远端下载并安装 0.2.0，退出码0，配置 dump 及官方 Skill Registry 识别成功，SKILL.md 哈希与发布候选相同；市场 GUI 按钮未实点。
- WorkBuddy 5.14.2：ZIP 的19文件、CRC、8必填元数据、3+3双语示例、引用与Python语法均通过静态检查；同名安装的GUI导入在独立环境中尚未证实，不覆盖用户旧技能。
- 官方 WorkBuddy/SkillHub 市场需本人进行开发者实名／人脸核验和平台审核；不接受密码、验证码或令牌聊天传输。DSH 社区市场投稿需遵守社区收录条件与维护者审核。

## 0.2.1（2026-12-31）
- 新增政府采购严重违法失信名单真实查询操作卡和兼容性说明。当前发布包重新构建并校验；0.2.0 既有宿主原生安装结果不代表 0.2.1 已完成全部宿主重新安装或新站独立实测。
