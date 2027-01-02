# 非诉网核助手 · Nonlit Legal Check

让现有 AI Agent 按已确认清单查询官方渠道，保留原生证据、同名候选和待核事项。面向 IPO、再融资、并购、股权激励及其他非诉公司核查。

## 安装（v0.2.2）

把下面这一句话直接发给支持 Agent Skills 的 AI：

> 请从 https://github.com/qyyyy1218/nonlit-legal-check/tree/main/skills/nonlit-webcheck-agent 安装这个 Skill 到当前宿主的技能目录，不走插件市场；如果已安装同名 Skill，先备份旧版，再原位更新。安装后检查 SKILL.md、references、scripts 和 integrations 是否齐全，并运行 scripts/doctor.py --json。

Codex、WorkBuddy 及其他支持 Agent Skills 的宿主均以 [单一 Skill 目录](skills/nonlit-webcheck-agent/) 为来源。宿主没有自动安装能力时，从 GitHub 下载仓库，按其正常导入方式安装其中的 nonlit-webcheck-agent 文件夹（保留目录层次）。无需额外插件市场、不改账号权限、不自动安装浏览器或模型。

**DeepSeek Harness（可选）**：在自定义插件索引添加 [DSH 市场索引](https://raw.githubusercontent.com/qyyyy1218/nonlit-legal-check/main/marketplace/dsh/index.json)。其他宿主不需要这个索引。市场包仅由同一 Skill 源目录构建。

## 使用

- “按我的网核 Excel 核查，保留网页原生 PDF、官方附件和截图；需登录时告诉我，我登录后继续。”
- “发现疑似风险、同名或身份无法确认的结果，直接记录原始候选，由我复核；不要额外追查。”
- “恢复昨天的待核事项，已取证的不要重复，汇总文件与未完成项。”

## 实测能力

|网站|已验证与当前限制|
|---|---|
|信用中国|曾正常通过图形验证码、实际读取企业详情；1月2日复测连续两次识别失败，未取查询结果，需正常接管；报告下载曾被浏览器拦截。|
|国家企业信用信息公示系统|曾通过汉字点选并查看唯一候选，但详情访问受限；1月2日官网直接出现 IP 异常及实名入口。|
|中国裁判文书网|实际提交后要求正常登录；本人登录后恢复原查询，尚未验证登录后的结果。|
|执行信息公开网|历史实测通过汉字点选并看到真实结果；完整证据及其他宿主待独立验证。|
|基金业协会、政府采购失信|正常公开查询已实测；基金业协会会员查询1月2日复测1条1页；完整证据采集待补。|
|监管官文、网页 PDF|官文真实取证；1月2日 Edge 原生打印2页，逐页显示查询日期时间、网址、页码，与原文保持一致。|

[官网操作卡与账号提示](skills/nonlit-webcheck-agent/references/sites.md) · [详细实测兼容性](skills/nonlit-webcheck-agent/references/compatibility.md) · [原生 PDF 验收](skills/nonlit-webcheck-agent/references/evidence-pdf.md)

验证码识别清楚时直接提交；模糊才放大、正常换图；失败交接，不阻塞独立网站。登录在用户本机由本人正常完成；不上传密码、验证码答案或客户资料。证据候选不是法律结论，疑似和同名记录由经办律师复核。

## 仓库结构

```
skills/nonlit-webcheck-agent/  唯一可安装 Skill（入口、参考、机械工具）
marketplace/dsh/              DSH 可选索引与发行构建
examples/                    虚构清单和候选底稿示例
tests/                       离线回归
```

核心要求 Python 3.11+；安装后按需运行只读体检。维护者在仓库根运行 `python -m unittest discover -s tests -v`。DSH 构建：`python marketplace/dsh/build.py --output <新目录>`。旧桌面工作台仍可在 [legacy-workbench](https://github.com/qyyyy1218/nonlit-legal-check/tree/legacy-workbench) 查看；旧版本从对应历史提交获得。

[许可证 Apache-2.0](LICENSE) · [安全说明](SECURITY.md)
