"""Exact physical client-area sizing through the Windows window manager.

Qt sizes are logical and rounded per monitor scale factor. Capture Mode needs
exact physical pixels, so it sets and reads them natively.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from PySide6.QtWidgets import QWidget

from src.core.capture import client_fits

logger = logging.getLogger(__name__)

_MONITOR_DEFAULTTONEAREST = 2
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class NativeClientSizer:
    """Set and read back a top-level window's client area in physical pixels."""

    def client_size(self, window: QWidget) -> tuple[int, int] | None:
        """Return the physical client size, or None when it cannot be read."""
        if sys.platform != "win32":
            return None
        rect = wintypes.RECT()
        handle = wintypes.HWND(int(window.winId()))
        if not ctypes.windll.user32.GetClientRect(handle, ctypes.byref(rect)):
            return None
        return rect.right - rect.left, rect.bottom - rect.top

    def apply(self, window: QWidget, width: int, height: int) -> str | None:
        """Resize the client area; return why the exact size was not reached."""
        if sys.platform != "win32":
            return "Exact capture sizes are only available on Windows."
        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        handle = wintypes.HWND(int(window.winId()))
        outer, client = wintypes.RECT(), wintypes.RECT()
        origin = wintypes.POINT(0, 0)
        monitor = _MonitorInfo()
        monitor.cbSize = ctypes.sizeof(_MonitorInfo)
        if not (
            user32.GetWindowRect(handle, ctypes.byref(outer))
            and user32.GetClientRect(handle, ctypes.byref(client))
            and user32.ClientToScreen(handle, ctypes.byref(origin))
            and user32.GetMonitorInfoW(
                wintypes.HMONITOR(
                    user32.MonitorFromWindow(handle, _MONITOR_DEFAULTTONEAREST)
                ),
                ctypes.byref(monitor),
            )
        ):
            return "Windows did not report the window and screen dimensions."
        work = monitor.rcWork
        work_size = (work.right - work.left, work.bottom - work.top)
        title_height = origin.y - outer.top
        if not client_fits((width, height), title_height, work_size):
            return (
                f"{width}×{height} does not fit on this screen. Available: "
                f"{work_size[0]}×{work_size[1] - title_height} below the title bar."
            )
        frame_width = (outer.right - outer.left) - client.right
        frame_height = (outer.bottom - outer.top) - client.bottom
        x = work.left + (work_size[0] - width) // 2 - (origin.x - outer.left)
        if not user32.SetWindowPos(
            handle,
            None,
            x,
            work.top,
            width + frame_width,
            height + frame_height,
            _SWP_NOZORDER | _SWP_NOACTIVATE,
        ):
            logger.warning("SetWindowPos failed: %s", ctypes.get_last_error())
            return "Windows refused to resize the window."
        return None
