"""列出安全警告对话框的子控件，并可按控件 ID 点击按钮（调试用）。"""
import ctypes
import sys
from ctypes import wintypes

user32 = ctypes.windll.user32
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetDlgCtrlID.argtypes = [wintypes.HWND]
user32.GetDlgCtrlID.restype = ctypes.c_int
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def text(hwnd):
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, 512)
    return buffer.value


def cls(hwnd):
    buffer = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(hwnd, buffer, 128)
    return buffer.value


dialog = int(sys.argv[1])
action = sys.argv[2] if len(sys.argv) > 2 else ""
children = []

def callback(child, _lparam):
    children.append((int(user32.GetDlgCtrlID(child)), child, cls(child), text(child)))
    return True

cb = WNDENUMPROC(callback)
user32.EnumChildWindows(dialog, cb, 0)
for cid, child, c, t in children:
    print(cid, child, c, repr(t))

if action == "run":
    # 标准按钮：IDOK=1 运行
    print("WM_COMMAND IDOK ->", user32.PostMessageW(dialog, 0x0111, 1, 0))
elif action == "cancel":
    print("WM_COMMAND IDCANCEL ->", user32.PostMessageW(dialog, 0x0111, 2, 0))
