"""验证 ChatGPT 模式会把当前截图传给 AI，并在帧结束后删除临时文件。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# 先导入 main（内部会先加载 onnxruntime，再加载 PyQt5），避免 Windows 下的访问冲突。
import main as main_module
from main import CaptureThread


def main() -> int:
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    old_samples = main_module.SAME_QUESTION_MAX_SAMPLES
    old_single = main_module.SINGLE_QUESTION_MODE
    main_module.SAME_QUESTION_MAX_SAMPLES = 1
    main_module.SINGLE_QUESTION_MODE = True

    class Shot:
        size = (64, 48)
        bgra = bytes([255, 255, 255, 255]) * (64 * 48)

    class FakeSct:
        def grab(self, region):
            return Shot()

    class FakeOCR:
        def recognize(self, image):
            return {
                "is_valid": True,
                "question": "测试题目？",
                "options": {"A": "甲", "B": "乙"},
                "question_type": "single_choice",
                "raw_text": "测试题目？\nA. 甲\nB. 乙",
                "question_anchor": "q1",
                "options_auto_labeled": False,
            }

    class FakeAI:
        provider_mode = "chatgpt_web_first"

        def __init__(self):
            self.paths = []
            self.exists_during = []

        def solve(self, data, temperature=None):
            path = data.get("screenshot_path")
            self.paths.append(path)
            self.exists_during.append(bool(path and os.path.isfile(path)))
            return {
                "answer": "A",
                "detail": "解析",
                "source": "ChatGPT网页",
                "question_type": "single_choice",
            }

    worker = CaptureThread()
    worker.region = {"left": 0, "top": 0, "width": 64, "height": 48}
    worker.target_hwnd = 0
    worker.sct = FakeSct()
    worker.ocr = FakeOCR()
    worker.ai = FakeAI()
    try:
        worker._process_frame()
        path = worker.ai.paths[0] if worker.ai.paths else None
        ok = (
            len(worker.ai.paths) == 1
            and bool(path)
            and worker.ai.exists_during == [True]
            and not os.path.exists(path)
            and worker.ai.paths[0] == worker.ai.paths[-1]
        )
    finally:
        main_module.SAME_QUESTION_MAX_SAMPLES = old_samples
        main_module.SINGLE_QUESTION_MODE = old_single
    print("PASS screenshot passed and cleaned" if ok else "FAIL screenshot wiring")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
