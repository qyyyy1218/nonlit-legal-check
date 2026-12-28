"""Native Windows system-DPI support for Tk 8.6.
Set process awareness before the first HWND. No OS settings are changed.
Single-monitor/restart-on-DPI-change design; not dynamic per-monitor support.
"""
from __future__ import annotations
import sys

_scale = 1.0

def enable_native_dpi():
    if sys.platform != "win32":
        return False
    import ctypes as c
    u = c.windll.user32
    # Respect existing system/per-monitor-aware executable manifests.
    try:
        current = u.GetThreadDpiAwarenessContext
        current.restype = c.c_void_p
        awareness = u.GetAwarenessFromDpiAwarenessContext
        awareness.argtypes = [c.c_void_p]
        if awareness(current()) > 0:
            return True
        set_process = u.SetProcessDpiAwarenessContext
        set_process.argtypes = [c.c_void_p]
        if set_process(c.c_void_p(-2)):
            return True
        # A host manifest may already fix process defaults. This GUI owns
        # the current thread; select System Aware before its first window.
        set_thread = u.SetThreadDpiAwarenessContext
        set_thread.argtypes = [c.c_void_p]
        set_thread.restype = c.c_void_p
        if set_thread(c.c_void_p(-2)):
            return awareness(current()) > 0
    except (AttributeError, OSError):
        pass
    try:
        return bool(u.SetProcessDPIAware() or u.IsProcessDPIAware())
    except (AttributeError, OSError):
        return False

def layout_scale(dpi, width, height):
    # Fit the existing minimum working viewport to the available display,
    # while keeping pixels native. The page layouts retain their own scroll.
    return max(1.0, min(dpi / 96.0, max(1.0, (width-48)/950), max(1.0,(height-100)/680)))

def configure(root):
    global _scale
    if sys.platform == "win32":
        dpi = float(root.winfo_fpixels("1i"))
        _scale = layout_scale(dpi, root.winfo_screenwidth(), root.winfo_screenheight())
    else:
        _scale = 1.0
    return _scale

def dp(value):
    if isinstance(value, tuple):
        return tuple(dp(v) for v in value)
    return round(value * _scale)

def font(family, pixels, *options):
    return (family, -max(1, dp(pixels)), *options)

def geometry(window, width, height):
    return f"{min(dp(width), max(320, window.winfo_screenwidth()-36))}x{min(dp(height), max(240, window.winfo_screenheight()-90))}"

def minsize(window, width, height):
    window.minsize(min(dp(width),max(320,window.winfo_screenwidth()-36)),
                   min(dp(height),max(240,window.winfo_screenheight()-90)))
