"""Test direct screenshot-to-GPT mode without OCR."""

import os
import tempfile

from ai_solver import DeepSeekSolver
from llm_providers import MODE_CHATGPT_WEB_ONLY
from main import CaptureThread


class FakeChatGPTClient:
    def __init__(self):
        self.calls = []

    def ask(self, prompt, **kwargs):
        self.calls.append((prompt, kwargs))
        return "解析：\n1. 根据截图内容判断。\n答案：B"


class FakeScreenshot:
    size = (8, 8)
    bgra = bytes(8 * 8 * 4)


class FakeScreenGrabber:
    def grab(self, region):
        return FakeScreenshot()


class FakeDirectSolver:
    def __init__(self):
        self.paths = []

    def solve_screenshot(self, path):
        self.paths.append(path)
        if not os.path.isfile(path):
            return {"answer": "?", "source": "error", "fatal": False}
        return {
            "answer": "B",
            "detail": "解析",
            "source": "chatgpt_web",
            "question_type": "screenshot",
        }


def main() -> int:
    fd, path = tempfile.mkstemp(prefix="autoanswer_test_", suffix=".png")
    os.close(fd)
    try:
        client = FakeChatGPTClient()
        solver = DeepSeekSolver(
            provider_mode=MODE_CHATGPT_WEB_ONLY,
            chatgpt_web_client=client,
        )
        result = solver.solve_screenshot(path)
        if len(client.calls) != 1:
            print(f"FAIL: expected 1 GPT call, got {len(client.calls)}")
            return 1
        prompt, kwargs = client.calls[0]
        if kwargs.get("image_path") != path:
            print("FAIL: screenshot was not passed to ChatGPT")
            return 1
        if "OCR" in prompt or "当前时间" in prompt:
            print("FAIL: direct prompt contains OCR/page text")
            return 1
        if "请只看本条消息中新上传的截图" not in prompt:
            print("FAIL: direct screenshot prompt missing")
            return 1
        if result.get("question_type") != "screenshot":
            print("FAIL: wrong result type")
            return 1
        if result.get("answer") != "B":
            print(f"FAIL: wrong parsed answer: {result.get('answer')!r}")
            return 1

        # The app path must work with OCR entirely disabled.
        worker = CaptureThread()
        worker.ocr = None
        worker.ai = FakeDirectSolver()
        worker.sct = FakeScreenGrabber()
        worker.target_hwnd = 0
        worker.region = {"left": 0, "top": 0, "width": 8, "height": 8}
        worker._process_screenshot_frame()
        if len(worker.ai.paths) != 1:
            print("FAIL: direct screenshot path did not call the solver")
            return 1
        print("PASS: screenshot-only direct GPT mode works")
        return 0
    finally:
        if os.path.exists(path):
            os.remove(path)


if __name__ == "__main__":
    raise SystemExit(main())
