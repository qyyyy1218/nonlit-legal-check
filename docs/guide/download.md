# 下载与首次使用（Windows）

本版为 Windows **源码 Alpha**，不是独立安装器。需要 Python 3.11+ 及 Tkinter；开发验收主要使用 Windows / Python 3.14，macOS、Linux 尚未独立验证。日常使用图形界面无需 Git 或编程经验。

## 1. 下载

- 推荐从 [v0.1.0a10 Alpha 发布页](https://github.com/qyyyy1218/nonlit-legal-check/releases/tag/v0.1.0a10) 选择 **Assets → Source code (zip)**，下载固定版本。也可从 [开发分支 ZIP](https://github.com/qyyyy1218/nonlit-legal-check/archive/refs/heads/main.zip) 或仓库首页绿色 **Code → Download ZIP** 获取最新开发版。
- 如 Releases 中已有经维护者标注的正式版本，可从相应版本的 **Assets → Source code (zip)** 下载固定版本；开发分支 ZIP 会随代码更新。没有列出的独立安装包，请勿从陌生下载站下载。参阅 [GitHub 官方 ZIP 下载说明](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives)。

## 2. 解压、运行

1. 在资源管理器右键 ZIP → **全部解压缩**，放到普通本机目录，不在压缩包窗口内运行。
2. 找到 `start-local.cmd`、`README.md` 和 `lztcore` 同级的目录，双击 `start-local.cmd`。已有适用 Python/Tkinter 时，启动器检查本机环境并打开工作台，不主动联网、不自动安装或上传。
3. 如果找不到 Python 或版本过旧，从 [Python 官方 Windows 下载](https://www.python.org/downloads/windows/) 获取 Python 3.11 或以上完整版本（普通 Intel/AMD 电脑选 64 位），安装时保留 Tcl/Tk、Tkinter 组件。按官方安装流程确保终端的 `python` 命令可用。
4. 安装后若需检查，在资源管理器地址栏输入 `powershell` 并回车，输入：

```powershell
python --version
python -m tkinter
```

第二条弹出 Tk 小窗口就表示组件存在，关闭即可。

## 3. 第一次操作

首页选 **其他导入方式 → 合成演练（非真实核查）**，建立虚构项目。按[上手教程](start-here.md)体验审核、待办、证据登记和输出。真实客户资料须另存于本机独立私有目录，不放入程序目录或 GitHub。

## 4. 启用 Excel、PDF 和 Word

基础界面及 CSV/Markdown 不需额外第三方 Python 包。普通 Excel、PDF/PNG 检查和 Word 等功能需安装相应组件，程序不会自行下载。

在 `start-local.cmd` 所在目录，点击资源管理器地址栏输入 `powershell` 后回车，将以下三行逐行运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[workpaper,office]"
.\.venv\Scripts\python.exe -B -X utf8 -m lztcore doctor --require xlsx-import --require word-report --require wide-pdf --require wide-image
```

若安装成功，回到文件夹双击 `start-local.cmd`；启动器优先使用该 `.venv`。安装可能需要联网。诊断只检查组件是否存在及版本，不代替合成项目的实际操作。若不需要这些功能，跳过即可。

| 用途 | 依赖 |
| --- | --- |
| XLSX 导入 / Excel 底稿 | openpyxl |
| PDF/PNG 检查与证据卷宗 | pypdf、Pillow（四表亦需 openpyxl） |
| Word 底稿 | python-docx |
| 自选四表模板 / 自配 MCP | 可选组 template / mcp；一般用户不需安装 |

## 遇到问题怎么办

在程序目录打开 PowerShell：

```powershell
.\start-local.cmd --doctor
```

| 现象 | 处理方式 |
| --- | --- |
| 找不到 Python，或版本太低 | 检查 `python --version`，按官方说明安装可信版本。 |
| 窗口不打开 | 检查 `python -m tkinter`；若有 .venv，检查该环境的 Python 是否正常。 |
| Excel/PDF/Word 功能缺失 | 按上一节安装并重新运行对应诊断。 |
| 安装依赖失败或网络受限 | 保留不含凭据的错误信息，请可信环境管理员协助；不盲目更换包源或反复安装。基础功能可先使用。 |
| 官网要求登录、验证码、企业授权 | 在「待我处理」由本人在正规官网完成；这不是安装故障。 |

诊断退出码 2 表示基础环境不满足，3 表示特定可选功能缺少组件或版本不确定。0 不表示真实官网全量核查成功。

升级前备份项目及证据到授权本地位置，将新版本解压到另一程序目录，不覆盖旧项目或旧审批。正式迁移指南未明确前，不承诺无损升级。

进阶：[MCP](mcp.md) · [贡献指南](../../CONTRIBUTING.md) · [第三方许可](../../THIRD_PARTY_NOTICES.md) · [安全报告](../../SECURITY.md)
