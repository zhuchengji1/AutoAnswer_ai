"""Windows 窗口绑定：把“识别范围”跟随到指定窗口的客户区。

实现基于 Win32 API（ctypes），不引入额外依赖。
"""
import ctypes
import json
import os
from ctypes import wintypes
from typing import Dict, Optional

user32 = ctypes.WinDLL("user32", use_last_error=True)

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


user32.GetForegroundWindow.restype = wintypes.HWND

user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL

user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int

user32.GetWindowThreadProcessId.argtypes = [
    wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
user32.ClientToScreen.restype = wintypes.BOOL

user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.EnumChildWindows.argtypes = [wintypes.HWND, WNDENUMPROC, wintypes.LPARAM]
user32.EnumChildWindows.restype = wintypes.BOOL
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

# Chromium 内核浏览器（Edge / Chrome）承载网页正文的子窗口
BROWSER_CONTENT_CLASSES = {
    "Chrome_RenderWidgetHostHWND",
    "MozillaContentWindowClass",
}
WDA_EXCLUDEFROMCAPTURE = 0x11


def enable_dpi_awareness() -> None:
    """在创建 Qt 窗口前声明 DPI 感知，保证窗口坐标与 mss 截屏像素一致。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def get_foreground_window() -> int:
    return int(user32.GetForegroundWindow() or 0)


def is_own_process_window(hwnd: int) -> bool:
    if not hwnd:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
    return int(pid.value) == os.getpid()


def is_valid_window(hwnd: int) -> bool:
    if not hwnd:
        return False
    return bool(user32.IsWindow(int(hwnd))) and bool(user32.IsWindowVisible(int(hwnd))) and not bool(user32.IsIconic(int(hwnd)))


def get_window_title(hwnd: int) -> str:
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(int(hwnd))
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(int(hwnd), buffer, length + 1)
    return buffer.value.strip()


def is_bindable_window(hwnd: int) -> bool:
    """可见、非最小化、有标题且不是本程序自己的窗口。"""
    return (
        is_valid_window(hwnd)
        and not is_own_process_window(hwnd)
        and bool(get_window_title(hwnd))
    )


def find_window_by_title(title: str) -> int:
    """按完整标题优先、包含关系次之查找窗口。"""
    title = (title or "").strip()
    if not title:
        return 0
    exact = []
    partial = []

    def callback(hwnd, _lparam):
        if not is_valid_window(hwnd) or is_own_process_window(hwnd):
            return True
        current = get_window_title(hwnd)
        if not current:
            return True
        if current == title:
            exact.append(int(hwnd))
        elif title in current or current in title:
            partial.append(int(hwnd))
        return True

    callback_ref = WNDENUMPROC(callback)
    user32.EnumWindows(callback_ref, 0)
    if exact:
        return exact[0]
    if partial:
        return partial[0]
    return 0


def _get_window_class(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(int(hwnd), buffer, 256)
    return buffer.value


def _client_region(hwnd: int) -> Optional[Dict[str, int]]:
    client = RECT()
    if not user32.GetClientRect(int(hwnd), ctypes.byref(client)):
        return None
    width = int(client.right - client.left)
    height = int(client.bottom - client.top)
    if width <= 1 or height <= 1:
        return None

    origin = POINT(0, 0)
    if not user32.ClientToScreen(int(hwnd), ctypes.byref(origin)):
        return None

    left = int(origin.x)
    top = int(origin.y)
    right = left + width
    bottom = top + height

    # 限制在虚拟桌面范围内，避免窗口部分移出屏幕时 mss 报错
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    if vw > 0 and vh > 0:
        left = max(left, vx)
        top = max(top, vy)
        right = min(right, vx + vw)
        bottom = min(bottom, vy + vh)

    if right <= left or bottom <= top:
        return None

    return {
        "left": left,
        "top": top,
        "width": right - left,
        "height": bottom - top,
    }


def _find_browser_content_region(hwnd: int) -> Optional[Dict[str, int]]:
    """浏览器窗口优先只截网页正文，排除标签栏、地址栏等界面元素。"""
    best = None
    best_area = 0

    def callback(child, _lparam):
        nonlocal best, best_area
        if not user32.IsWindowVisible(child):
            return True
        if _get_window_class(child) not in BROWSER_CONTENT_CLASSES:
            return True
        region = _client_region(child)
        if region is None:
            return True
        area = region["width"] * region["height"]
        if area > best_area:
            best = region
            best_area = area
        return True

    callback_ref = WNDENUMPROC(callback)
    user32.EnumChildWindows(int(hwnd), callback_ref, 0)
    return best


def get_window_region(hwnd: int) -> Optional[Dict[str, int]]:
    """返回窗口内容区在屏幕上的矩形，适合直接喂给 mss.grab()。"""
    hwnd = int(hwnd or 0)
    if not is_valid_window(hwnd):
        return None

    # Edge/Chrome 等 Chromium 窗口：优先只截网页正文区域
    browser_region = _find_browser_content_region(hwnd)
    if browser_region is not None:
        return browser_region

    return _client_region(hwnd)


def exclude_window_from_capture(hwnd: int) -> bool:
    """让窗口不出现在屏幕截取中（WDA_EXCLUDEFROMCAPTURE）。"""
    try:
        return bool(user32.SetWindowDisplayAffinity(
            int(hwnd), WDA_EXCLUDEFROMCAPTURE
        ))
    except Exception:
        return False


def save_target_file(path: str, hwnd: int) -> Dict[str, object]:
    data = {"hwnd": int(hwnd), "title": get_window_title(hwnd)}
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    return data


def load_target_file(path: str) -> int:
    """读取绑定的窗口；句柄失效时按保存的标题重新查找。"""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (FileNotFoundError, ValueError, OSError):
        return 0

    hwnd = int(data.get("hwnd") or 0)
    saved_title = str(data.get("title") or "").strip()
    if is_bindable_window(hwnd):
        current = get_window_title(hwnd)
        if not saved_title or current == saved_title or saved_title in current or current in saved_title:
            return hwnd
    return find_window_by_title(saved_title)
