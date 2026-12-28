# Windows 公开便携版构建

请按 [公开版构建与再分发说明](README-public-build.md) 操作。本仓库源码保留 Word/MCP 等可选组件；公开 Windows 便携版只打包律师直接查询与 Excel/PDF 取证所需的必要组件，不捆绑 Word、MCP、cryptography、lxml 或 AVIF 模块。依赖及原始许可见同目录，打包产物不应包含任何客户资料。

Windows 10/11 x64；使用系统 Microsoft Edge，缺少 VC 运行库请从微软官方渠道安装。EXE 未签名，发布时附 SHA-256。二进制组件受各自许可证约束，项目源码适用 Apache 2.0。
