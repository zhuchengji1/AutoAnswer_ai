"""Offline installation check for AutoAnswer_ai.

Run after setup.bat:
    .venv\\Scripts\\python.exe verify_install.py

No network request is made and no API key is required. Both ChatGPT and
DeepSeek are used through their web pages in dedicated Microsoft Edge debug
windows; the user logs in there once.

Exit codes:
    0 = dependencies and browser tooling are ready
    1 = missing dependency / unsupported environment / missing Edge
"""
import importlib
import os
import sys


MODULES = [
    # Keep onnxruntime first: on Windows + Python 3.14, importing PyQt5 first
    # can crash onnxruntime's native initialization.
    ("onnxruntime", "onnxruntime"),
    ("PyQt5", "PyQt5"),
    ("mss", "mss"),
    ("PIL", "Pillow"),
    ("keyboard", "keyboard"),
    ("rapidocr_onnxruntime", "rapidocr_onnxruntime"),
    ("cv2", "opencv-python"),
]


def main() -> int:
    problems = []
    if os.name != "nt":
        problems.append("this build currently targets Windows 10/11")
    if sys.version_info < (3, 10):
        problems.append(f"Python 3.10+ required, found {sys.version.split()[0]}")

    missing = []
    for module_name, pip_name in MODULES:
        try:
            importlib.import_module(module_name)
        except Exception as exc:  # pylint: disable=broad-except
            missing.append(f"{pip_name} ({exc})")
    if missing:
        problems.append("missing packages: " + ", ".join(missing))

    provider_mode = "chatgpt_web_only"
    try:
        import config  # loads .env from the project directory
        provider_mode = str(
            getattr(config, "AI_PROVIDER_MODE", "chatgpt_web_only")
            or "chatgpt_web_only"
        ).strip().lower()
    except Exception as exc:  # pylint: disable=broad-except
        problems.append(f"config.py failed to load: {exc}")

    try:
        from chatgpt_browser import find_edge_executable
        if not find_edge_executable():
            problems.append(
                "Microsoft Edge was not found; the web modes need the "
                "dedicated Edge debug browser"
            )
    except Exception as exc:  # pylint: disable=broad-except
        problems.append(f"Edge detection failed: {exc}")

    if problems:
        print("AutoAnswer_ai is not ready:")
        for item in problems:
            print("  - " + item)
        print("Fix the items above, then rerun this check.")
        return 1

    print("AutoAnswer_ai is ready.")
    print("  - Python:", sys.version.split()[0])
    print("  - Platform:", sys.platform)
    print("  - Dependencies: OK")
    print("  - Microsoft Edge: found")
    print("  - AI_PROVIDER_MODE:", provider_mode)
    print("  - No DeepSeek/ChatGPT API key is required.")
    if provider_mode == "deepseek":
        print(
            "  - DeepSeek web only: start.bat auto-opens the dedicated Edge; "
            "log in to https://chat.deepseek.com/ there once."
        )
    elif provider_mode == "chatgpt_web_first":
        print(
            "  - ChatGPT web: start.bat auto-opens the dedicated Edge; "
            "log in to https://chatgpt.com/ there once."
        )
        print(
            "  - DeepSeek web fallback is enabled: the app opens a separate "
            "debug Edge window; log in to https://chat.deepseek.com/ there once."
        )
    else:
        print(
            "  - ChatGPT web only: start.bat auto-opens the dedicated Edge; "
            "log in to https://chatgpt.com/ there once."
        )
        print(
            "  - DeepSeek backup is disabled. No DeepSeek window is opened. "
            "Choose Y at the start.bat prompt for one run, or set "
            "AI_PROVIDER_MODE=chatgpt_web_first in .env."
        )
    print(
        "  - Keep the debug Edge window(s) open while using the app. "
        "The browser never stores a plaintext API key."
    )
    print(
        "Next: start.bat, bind the question window (Ctrl+Alt+B), then "
        "click a mouse side button (X1/X2) once per question (or Ctrl+F3); "
        "it sends the raw screenshot to GPT (no OCR)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
