"""Offline installation check for AutoAnswer_ai.

Run after setup.bat:
    .venv\\Scripts\\python.exe verify_install.py

No API request is made. The API key is only checked for presence and never printed.
Exit codes:
    0 = ready
    1 = missing dependency / unsupported environment
    2 = key is missing or still the placeholder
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
    ("openai", "openai"),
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

    key_ready = False
    key_problem = ""
    try:
        import config  # loads .env from the project directory
        key = str(getattr(config, "DEEPSEEK_API_KEY", "") or "").strip()
        if not key or key == "sk-your-api-key-here":
            key_problem = (
                "DEEPSEEK_API_KEY is missing or still the placeholder. "
                "Edit .env and add your DeepSeek API key."
            )
        else:
            key_ready = True
    except Exception as exc:  # pylint: disable=broad-except
        problems.append(f"config.py failed to load: {exc}")

    if problems:
        print("AutoAnswer_ai is not ready:")
        for item in problems:
            print("  - " + item)
        print("Fix the items above, then rerun this check.")
        return 1

    if not key_ready:
        print("Dependencies and Python version are OK.")
        print("  - " + key_problem)
        print("After setting the key, rerun verify_install.py.")
        return 2

    print("AutoAnswer_ai is ready.")
    print("  - Python:", sys.version.split()[0])
    print("  - Platform:", sys.platform)
    print("  - Dependencies: OK")
    print("  - DEEPSEEK_API_KEY: present (value hidden)")
    print("Next: start.bat, open the question page, press Ctrl+Alt+B, then Ctrl+F2.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
