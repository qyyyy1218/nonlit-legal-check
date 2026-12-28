# 第三方依赖与来源说明 / Third-party dependency information

此文列出公开核心源码的直接运行时/构建依赖信息及已观察到的本地版本许可元数据，供使用者和维护者复核。项目版权及 Apache-2.0 许可见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。这些文件不重新许可第三方库、官方网站内容、模型、商标、客户资料或第三方服务数据。

本源码版未捆绑第三方 Python 运行库、解释器、浏览器二进制、模型权重或商业服务数据；核心无 pip 必选运行依赖。用户选择安装可选组件时，应通过可信来源取得并遵守各组件及实际解析的传递依赖的许可证。以下表格是对本地已安装包元数据的观察，不代表对所有版本、传递库、权利文件、分发义务或漏洞完成核验。上游项目链接供查阅实际发行物所载许可证、NOTICE及来源，不由此文件替代或变更其条款。

| 用途 / 组件 | `pyproject.toml` 声明 | 已观察版本及许可元数据 | 上游项目 |
| --- | --- | --- | --- |
| Python 标准库、系统 Tkinter/Tcl/Tk | Python >=3.11 | 系统组件、不随源包分发；实际发行版条款另行核查 | [Python](https://www.python.org/), [Tcl/Tk](https://www.tcl.tk/) |
| 构建 setuptools | >=77 | 81.0.0 / MIT | [setuptools](https://pypi.org/project/setuptools/) |
| openpyxl（excel、template、workpaper、office） | >=3.1,<4 | 3.1.5 / MIT | [openpyxl](https://pypi.org/project/openpyxl/) |
| defusedxml（template） | >=0.7.1,<1 | 0.7.1 / PSFL | [defusedxml](https://pypi.org/project/defusedxml/) |
| pypdf（workpaper） | >=5 | 7.4.2 / BSD-3-Clause | [pypdf](https://pypi.org/project/pypdf/) |
| Pillow（workpaper） | >=10 | 13.0.0 / MIT-CMU | [Pillow](https://pypi.org/project/Pillow/) |
| python-docx（office） | >=1.2,<2 | 1.2.0 / MIT | [python-docx](https://pypi.org/project/python-docx/) |
| MCP SDK（mcp） | >=1.27.2,<2 | 1.27.2 / MIT | [mcp](https://pypi.org/project/mcp/) |

例如，本地观察到的部分传递依赖包括 et-xmlfile 2.0.0（MIT）、lxml 6.0.2（BSD-3-Clause）、typing-extensions 4.15.0（PSF-2.0），MCP 的实际依赖树还包括网络、数据校验及平台组件等；这不是完整 SBOM、锁文件或法律合规证明。若将来把依赖、运行时、浏览器、模型或安装器打入发行包，应按最终平台和解析版本重新审核许可、来源、归属声明及附带通知，再批准该独立制品。

当前公开核心不含 PyMuPDF 相关高级打印审阅、独立局部覆盖审阅或 OCR 引擎执行路径，不分发这些库或模型，也不通过安装依赖恢复功能。独立私有版本不在此发行范围。浏览器扩展仅包含本项目源码，需用户自行审阅合法加载；浏览器及其独立许可不因此改变。开发验证所用外部 Python/Node/Chromium 等工具不作为本源包运行库分发。商业数据服务和政府官网另有使用权限、合同及隐私要求。

显示名“非诉网核助手”、公开规则来源和引用见 [RIGHTS.md](docs/development/rights.md)、[SOURCES.md](docs/reference/sources.md)。本项目不授予第三方专利、商标、专有数据或网站访问权；尚未完成正式专利实施自由（FTO）或商标清查。Apache-2.0 的权利范围以其自身条款为准，并不证明所有外部来源权利已核定。


## Windows 公开便携版
源码与第三方二进制各适用各自许可。公开版的打包配置、锁定构建依赖及原始许可材料见 [packaging](packaging/README.md)；最终 ZIP 同时附带其实际随包许可证和第三方通知。公开便携版不包含 Word/MCP 可选组件、lxml、cryptography 或 AVIF 模块；有关源代码可选功能请按各依赖项目许可安装使用。系统 Edge 和官方 Microsoft VC 运行库由用户本机提供，不随包分发系统运行库文件。


### 人工PDF候选可选解析

源码版人工PDF候选内容核验可由用户另行选择安装 PyMuPDF（`manual-pdf` extra）；其上游许可为 AGPL-3.0 或商业许可（https://pymupdf.readthedocs.io/en/latest/about.html）。公开 Windows EXE 和 ZIP 不分发 PyMuPDF/fitz 或任何 AGPL 库；不经独立权属审查不应将该库打包公开。这仅验证候选 PDF 内容与已绑定事项，不代表官方证据或法律结论。
