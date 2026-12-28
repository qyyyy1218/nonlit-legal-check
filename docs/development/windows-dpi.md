# Windows 高 DPI 显示适配

桌面入口在创建 Tk 窗口前启用 Windows System DPI Awareness，避免在当次登录的系统 DPI 下由 Windows 放大低分辨率位图。依据实际屏幕空间缩放字号、窗口尺寸和常见控件间距。若外接不同缩放率的显示器或修改系统缩放，请重新启动程序；当前 Tk 8.6 实现不是动态逐屏 DPI 适配。不会改动系统显示设置。

源码入口：正常运行 `start-local.cmd`。后续构建独立 Windows EXE 应使用同目录的 `windows-dpi.manifest` 作为 DPI 设置参考并合并到实际应用 manifest，重新构建并验证成品。仅凭源代码测试不能宣称已验收 EXE。

参考：[Microsoft Windows DPI awareness](https://learn.microsoft.com/en-us/windows/win32/hidpi/setting-the-default-dpi-awareness-for-a-process)。
