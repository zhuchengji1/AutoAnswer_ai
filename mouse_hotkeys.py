"""Windows 全局鼠标按键监听（手动触发识别）。

程序默认监听鼠标 **X1/X2 侧键**（也可以配置中键）。使用低层鼠标钩子，在
回调中返回非零值把消息吞掉：浏览器不会收到侧键后退/前进或中键自动滚动等
默认行为，而是只由 AutoAnswer 触发一次手动识别。程序退出时卸载钩子，
鼠标按键恢复正常用途。
"""

from __future__ import annotations

import ctypes
import logging
import os
import threading
from ctypes import wintypes
from typing import Callable, Iterable, Optional, Set

logger = logging.getLogger(__name__)

WH_MOUSE_LL = 14
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_QUIT = 0x0012
XBUTTON1 = 1
XBUTTON2 = 2

_BUTTON_NAMES = {"middle", "x1", "x2"}

if os.name == "nt":
    class _MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("pt", wintypes.POINT),
            ("mouseData", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    _LRESULT = ctypes.c_ssize_t
    _HOOKPROC = ctypes.WINFUNCTYPE(
        _LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
    )
else:  # pragma: no cover - the application targets Windows
    _MSLLHOOKSTRUCT = None
    _LRESULT = ctypes.c_ssize_t
    _HOOKPROC = None


class MouseButtonHook:
    """监听并拦截指定鼠标按键；按键按下时触发回调。"""

    def __init__(
        self,
        on_trigger: Callable[[], None],
        buttons: Iterable[str] = ("x1", "x2"),
    ):
        self._on_trigger = on_trigger
        self._buttons: Set[str] = {
            str(button).lower()
            for button in buttons
            if str(button).lower() in _BUTTON_NAMES
        }
        self._thread: Optional[threading.Thread] = None
        self._thread_id = 0
        self._hook = None
        self._callback = None
        self._ready = threading.Event()
        self._running = threading.Event()
        self._user32 = None
        self._last_error = ""

    @property
    def last_error(self) -> str:
        return self._last_error

    def start(self) -> bool:
        if os.name != "nt" or not self._buttons:
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._ready.clear()
        self._running.set()
        self._thread = threading.Thread(
            target=self._run, name="AutoAnswerMouseHook", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(5.0):
            self._last_error = "鼠标钩子启动超时"
            logger.warning(self._last_error)
            return False
        if self._hook is None:
            logger.warning("鼠标按键钩子未安装: %s", self._last_error or "未知原因")
            return False
        return True

    def stop(self) -> None:
        self._running.clear()
        user32 = self._user32
        thread_id = self._thread_id
        if user32 is not None and thread_id:
            try:
                user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
            except Exception:  # pylint: disable=broad-except
                pass
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        self._thread = None
        self._thread_id = 0
        self._hook = None
        self._callback = None

    def _run(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._user32 = user32
        self._thread_id = kernel32.GetCurrentThreadId()
        try:
            user32.SetWindowsHookExW.argtypes = [
                ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD
            ]
            user32.SetWindowsHookExW.restype = ctypes.c_void_p
            user32.CallNextHookEx.argtypes = [
                ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
            ]
            user32.CallNextHookEx.restype = _LRESULT
            user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
            user32.UnhookWindowsHookEx.restype = wintypes.BOOL
            user32.GetMessageW.argtypes = [
                ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                wintypes.UINT, wintypes.UINT,
            ]
            user32.GetMessageW.restype = ctypes.c_int
            user32.PeekMessageW.argtypes = [
                ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                wintypes.UINT, wintypes.UINT, wintypes.UINT,
            ]
            user32.PeekMessageW.restype = wintypes.BOOL
            # Create this thread's message queue before installing the hook.
            # A low-level hook is dispatched through the installing thread's
            # queue; creating it explicitly avoids a silent no-callback hook.
            queue_probe = wintypes.MSG()
            user32.PeekMessageW(
                ctypes.byref(queue_probe), None, 0, 0, 0
            )

            self._callback = _HOOKPROC(self._proc)
            hook = user32.SetWindowsHookExW(
                WH_MOUSE_LL, self._callback, None, 0
            )
            if not hook:
                self._last_error = f"SetWindowsHookExW 失败 (error={ctypes.GetLastError()})"
                logger.warning(self._last_error)
                self._ready.set()
                return
            self._hook = hook
            self._ready.set()
            msg = wintypes.MSG()
            while self._running.is_set():
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:  # pylint: disable=broad-except
            self._last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("鼠标按键钩子异常: %s", exc)
            self._ready.set()
        finally:
            try:
                if self._hook:
                    user32.UnhookWindowsHookEx(self._hook)
            except Exception:  # pylint: disable=broad-except
                pass
            self._hook = None

    def _trigger(self) -> None:
        try:
            self._on_trigger()
        except Exception:  # pylint: disable=broad-except
            logger.exception("鼠标按键回调失败")

    def _proc(self, n_code: int, w_param: int, l_param: int) -> int:
        user32 = self._user32 or ctypes.windll.user32
        if n_code >= 0:
            if w_param in (WM_MBUTTONDOWN, WM_MBUTTONUP):
                if "middle" in self._buttons:
                    if w_param == WM_MBUTTONDOWN:
                        self._trigger()
                    return 1
            elif w_param in (WM_XBUTTONDOWN, WM_XBUTTONUP):
                try:
                    info = ctypes.cast(
                        l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)
                    ).contents
                    xbutton = (int(info.mouseData) >> 16) & 0xFFFF
                except Exception:  # pylint: disable=broad-except
                    logger.exception("解析鼠标侧键事件失败")
                    xbutton = 0
                name = "x1" if xbutton == XBUTTON1 else (
                    "x2" if xbutton == XBUTTON2 else ""
                )
                if name in self._buttons:
                    if w_param == WM_XBUTTONDOWN:
                        self._trigger()
                    # Return nonzero for both down/up so the browser does not
                    # receive the button as back/forward.
                    return 1
        try:
            return int(user32.CallNextHookEx(None, n_code, w_param, l_param))
        except Exception:  # pylint: disable=broad-except
            return 0


__all__ = ["MouseButtonHook"]
