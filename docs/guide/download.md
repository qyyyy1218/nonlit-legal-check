# 下载与首次使用（Windows）

## 推荐：便携 EXE

1. 打开 [固定版本发布页 v0.1.0a13](https://github.com/qyyyy1218/nonlit-legal-check/releases/tag/v0.1.0a13)，在 Assets 选择标注 Windows x64 的便携 ZIP（若发布页尚未列出该包，请使用下方源码方式）。
2. 按发布页提供的 SHA-256 核验 ZIP；右键「全部解压缩」，放到普通本机文件夹。不要在压缩包内运行，也不要只复制 exe。
3. 双击文件夹内 **非诉网核助手.exe**。适用于 Windows 10/11 x64，自动查询使用本机已安装的 Microsoft Edge；无需另外安装 Python。若提示缺少 Microsoft Visual C++ 运行库，请使用 [微软官方 Visual C++ Redistributable 下载](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) 安装 x64 版本。试用包未签名，下载来源和哈希须明确认可。

公开便携版只含 Excel、PDF 和公开公告自动查验所需组件，不含 Word/MCP 可选服务；这些功能请使用源码安装方式。不要把客户文件放进程序目录。

## 源码使用

在同一发布页下载 **Source code (zip)**，完整解压到普通本机文件夹。需要 [Python 官方 Windows 3.11 或以上](https://www.python.org/downloads/windows/)，安装 Tcl/Tk、Tkinter。基础界面双击 start-local.cmd；程序不会自行安装依赖。

如果需要自动查询、Excel/PDF、可选 Word 或 MCP，在源码目录按需安装：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[automation,workpaper]"
# 可选 Word / MCP（源码环境，用户按需安装）
.\.venv\Scripts\python.exe -m pip install ".[office,mcp]"
```

已有 Python/Tkinter 时启动器可直接运行，优先使用 .venv。不要从陌生网站获取可执行文件。自动查询只访问已接入的公开入口，受限任务仍待办。

## 使用与升级

首页选择「导入 Excel / CSV」，已有清单直接预览，参见[已有核查清单](existing-checklist.md)。也可以用其他导入方式中的合成演练。升级用新程序目录，不覆盖旧工作项目；旧预览项目若未生成本地快照校验，请重新从原 Excel 导入后使用自动核查。真实资料始终另存本地授权目录。

进阶：[第三方许可](../../THIRD_PARTY_NOTICES.md) · [源码打包](../../packaging/README.md) · [安全报告](../../SECURITY.md)。

便携版不包含 AVIF、依赖 cryptography 的加密 PDF、Word 和 MCP；源代码可按指南安装相应可选组件。


人工PDF候选附加不包含于 Windows 便携包。源码版需要该功能时，可在独立环境按上游许可选择安装 `pip install ".[manual-pdf]"`；这不会恢复 OCR 或高级打印审阅。
