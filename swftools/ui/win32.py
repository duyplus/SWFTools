"""Win32 ctypes helpers for HiDPI, dark titlebar, and native WM_DROPFILES drag-and-drop."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import tkinter as tk
from pathlib import Path
from typing import Callable

_IS_WINDOWS = os.name == "nt"

LRESULT = ctypes.c_ssize_t
UINT_PTR = ctypes.c_size_t
DWORD_PTR = ctypes.c_size_t
HDROP = ctypes.c_void_p

WM_NCDESTROY = 0x0082
WM_DROPFILES = 0x0233
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

if _IS_WINDOWS:
    _SUBCLASSPROC = ctypes.WINFUNCTYPE(
        LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, UINT_PTR, DWORD_PTR
    )
else:
    _SUBCLASSPROC = None  # type: ignore[assignment]


def enable_dpi_awareness() -> None:
    """Enable per-monitor / system DPI awareness on Windows."""
    if not _IS_WINDOWS:
        return
    try:
        shcore = ctypes.windll.shcore
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            user32 = ctypes.windll.user32
            user32.SetProcessDPIAware.argtypes = []
            user32.SetProcessDPIAware.restype = wt.BOOL
            user32.SetProcessDPIAware()
        except Exception:
            pass


def get_toplevel_hwnd(root: tk.Misc) -> int:
    """Return the outer Win32 HWND for a Tk toplevel/root window."""
    if not _IS_WINDOWS:
        return 0
    root.update_idletasks()
    child_hwnd = root.winfo_id()
    user32 = ctypes.windll.user32
    user32.GetParent.argtypes = [wt.HWND]
    user32.GetParent.restype = wt.HWND
    parent_hwnd = user32.GetParent(child_hwnd)
    return int(parent_hwnd or child_hwnd)


def apply_dark_titlebar(root: tk.Misc, dark: bool = True) -> bool:
    """Enable Windows 10/11 immersive dark titlebar on the Tk window."""
    if not _IS_WINDOWS:
        return False
    hwnd = get_toplevel_hwnd(root)
    if not hwnd:
        return False
    try:
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmSetWindowAttribute.argtypes = [
            wt.HWND,
            wt.DWORD,
            ctypes.c_void_p,
            wt.DWORD,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        val = ctypes.c_int(1 if dark else 0)
        ok = False
        for attr in (DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD):
            hr = dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
            if hr == 0:
                ok = True
                break
        if dark:
            # Windows 11 seamless caption/text/border colors (best-effort; ignored on Win10)
            for attr, colorref in (
                (DWMWA_CAPTION_COLOR, 0x001A0E09),
                (DWMWA_TEXT_COLOR, 0x00FCFAF8),
                (DWMWA_BORDER_COLOR, 0x0037291F),
            ):
                cval = ctypes.c_int(colorref)
                dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(cval), ctypes.sizeof(cval))
        return ok
    except Exception:
        return False
    return False


class WindowsFileDropTarget:
    """Subclasses a Tk toplevel HWND to receive WM_DROPFILES from Windows Explorer."""

    def __init__(self, root: tk.Tk, on_drop: Callable[[list[Path]], None], subclass_id: int = 1) -> None:
        self._root = root
        self._on_drop = on_drop
        self._subclass_id = subclass_id
        self._hwnd: int = 0
        self._proc = None
        self._attached = False

    def attach(self) -> bool:
        """Attach DragAcceptFiles + SetWindowSubclass to the toplevel HWND."""
        if not _IS_WINDOWS or self._attached:
            return False

        hwnd = get_toplevel_hwnd(self._root)
        if not hwnd:
            return False

        comctl32 = ctypes.windll.comctl32
        comctl32.SetWindowSubclass.argtypes = [wt.HWND, _SUBCLASSPROC, UINT_PTR, DWORD_PTR]
        comctl32.SetWindowSubclass.restype = wt.BOOL
        comctl32.DefSubclassProc.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        comctl32.DefSubclassProc.restype = LRESULT
        comctl32.RemoveWindowSubclass.argtypes = [wt.HWND, _SUBCLASSPROC, UINT_PTR]
        comctl32.RemoveWindowSubclass.restype = wt.BOOL

        shell32 = ctypes.windll.shell32
        shell32.DragAcceptFiles.argtypes = [wt.HWND, wt.BOOL]
        shell32.DragAcceptFiles.restype = None
        shell32.DragQueryFileW.argtypes = [HDROP, wt.UINT, wt.LPWSTR, wt.UINT]
        shell32.DragQueryFileW.restype = wt.UINT
        shell32.DragFinish.argtypes = [HDROP]
        shell32.DragFinish.restype = None

        self._comctl32 = comctl32
        self._shell32 = shell32
        self._proc = _SUBCLASSPROC(self._wnd_proc)
        ok = bool(comctl32.SetWindowSubclass(hwnd, self._proc, self._subclass_id, 0))
        if not ok:
            self._proc = None
            return False

        shell32.DragAcceptFiles(hwnd, True)
        self._hwnd = hwnd
        self._attached = True
        return True

    def _wnd_proc(
        self,
        hwnd: int,
        msg: int,
        wparam: int,
        lparam: int,
        _uid: int,
        _ref_data: int,
    ) -> int:
        if msg == WM_DROPFILES:
            hdrop = ctypes.c_void_p(wparam)
            paths: list[Path] = []
            try:
                count = self._shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
                for i in range(count):
                    length = self._shell32.DragQueryFileW(hdrop, i, None, 0)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        self._shell32.DragQueryFileW(hdrop, i, buf, length + 1)
                        paths.append(Path(buf.value))
            finally:
                self._shell32.DragFinish(hdrop)

            if paths:
                try:
                    self._root.after(0, self._on_drop, paths)
                except tk.TclError:
                    pass
            return 0

        if msg == WM_NCDESTROY:
            comctl32 = self._comctl32
            self.detach()
            return int(comctl32.DefSubclassProc(hwnd, msg, wparam, lparam))

        return int(self._comctl32.DefSubclassProc(hwnd, msg, wparam, lparam))

    def detach(self) -> None:
        """Idempotently remove subclass and disable DragAcceptFiles."""
        if not self._attached:
            return
        hwnd = self._hwnd
        proc = self._proc
        self._attached = False
        self._hwnd = 0
        self._proc = None
        try:
            self._shell32.DragAcceptFiles(hwnd, False)
        except Exception:
            pass
        try:
            if proc is not None:
                self._comctl32.RemoveWindowSubclass(hwnd, proc, self._subclass_id)
        except Exception:
            pass
