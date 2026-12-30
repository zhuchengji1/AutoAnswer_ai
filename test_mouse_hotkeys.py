"""Test mouse side-button mapping and hook installation."""

import ctypes

from mouse_hotkeys import (
    MouseButtonHook,
    WM_MBUTTONDOWN,
    WM_MBUTTONUP,
    WM_XBUTTONDOWN,
    WM_XBUTTONUP,
    XBUTTON1,
    XBUTTON2,
    _MSLLHOOKSTRUCT,
)


def _xbutton_pointer(xbutton: int, holder: list) -> int:
    info = _MSLLHOOKSTRUCT()
    info.mouseData = xbutton << 16
    holder.append(info)
    return ctypes.cast(ctypes.byref(info), ctypes.c_void_p).value


def main() -> int:
    triggered = []

    def on_trigger():
        triggered.append(1)

    hook = MouseButtonHook(on_trigger, buttons=("middle",))

    # Middle is still supported as an optional button.
    if hook._proc(0, WM_MBUTTONDOWN, 0) != 1:
        print("FAIL: middle down was not swallowed")
        return 1
    if hook._proc(0, WM_MBUTTONUP, 0) != 1:
        print("FAIL: middle up was not swallowed")
        return 1
    if len(triggered) != 1:
        print(f"FAIL: expected 1 middle trigger, got {len(triggered)}")
        return 1

    side_triggered = []
    side_hook = MouseButtonHook(
        lambda: side_triggered.append(1), buttons=("x1", "x2")
    )
    for button in (XBUTTON1, XBUTTON2):
        holder = []
        pointer = _xbutton_pointer(button, holder)
        if side_hook._proc(0, WM_XBUTTONDOWN, pointer) != 1:
            print(f"FAIL: X{button} down was not swallowed")
            return 1
        pointer = _xbutton_pointer(button, holder)
        if side_hook._proc(0, WM_XBUTTONUP, pointer) != 1:
            print(f"FAIL: X{button} up was not swallowed")
            return 1
    if len(side_triggered) != 2:
        print(f"FAIL: expected 2 side triggers, got {len(side_triggered)}")
        return 1

    # Install the real low-level hook (the app uses x1/x2) and cleanly remove it.
    if not side_hook.start():
        print("FAIL: hook did not start:", side_hook.last_error)
        return 1
    side_hook.stop()
    print("PASS: side-button mapping and hook installation work")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
