"""测试窗口查找、客户区坐标与窗口绑定文件。"""
import os
import time

from window_target import (
    find_window_by_title,
    get_foreground_window,
    get_window_region,
    get_window_title,
    is_bindable_window,
    load_target_file,
    save_target_file,
)

TITLE = "AutoAnswer 练习窗口"


def main() -> int:
    hwnd = 0
    for _ in range(50):
        hwnd = find_window_by_title(TITLE)
        if hwnd:
            break
        time.sleep(0.2)

    print("hwnd:", hwnd)
    if not hwnd:
        print("未找到练习窗口")
        return 1
    print("title:", get_window_title(hwnd))
    print("bindable:", is_bindable_window(hwnd))
    print("region:", get_window_region(hwnd))
    print("foreground:", get_foreground_window(), get_window_title(get_foreground_window()))

    path = "window_target_test.json"
    save_target_file(path, hwnd)
    loaded = load_target_file(path)
    print("saved and loaded:", loaded, "matches:", loaded == hwnd)
    with open(path, encoding="utf-8") as handle:
        print(handle.read())
    os.remove(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
