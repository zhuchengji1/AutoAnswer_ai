"""验证答案和解析在长时间、状态提示后仍然保留。"""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication

import overlay

ANSWER = (
    "1. 清洁环保，不排放污染物。\n"
    "2. 资源丰富且可再生。\n"
    "3. 可减少对化石能源的依赖。"
)


def main() -> int:
    overlay.POSITION_FILE = os.path.abspath("test_overlay_position.json")
    if os.path.exists(overlay.POSITION_FILE):
        os.remove(overlay.POSITION_FILE)

    app = QApplication([])
    widget = overlay.AnswerOverlay()
    widget.show_answer({
        "answer": ANSWER,
        "detail": "这是一段比较长的答案解析，用来测试是否会一直保留。",
        "source": "DeepSeek",
        "question_type": "open_ended",
    })
    app.processEvents()
    expected_answer = widget.answer_label.text()
    expected_detail = widget.detail_label.text()

    widget.show_message("正在识别...")
    app.processEvents()
    if widget.answer_label.text() != expected_answer:
        print("FAIL: answer changed by status message")
        return 1
    if widget.detail_label.text() != expected_detail:
        print("FAIL: detail changed by status message")
        return 1

    end = time.time() + 16
    while time.time() < end:
        app.processEvents()
        time.sleep(0.2)
    app.processEvents()
    if widget.answer_label.text() != expected_answer:
        print("FAIL: answer did not persist")
        return 1
    if widget.detail_label.text() != expected_detail:
        print("FAIL: detail did not persist")
        return 1

    print("PASS: answer and detail persisted for 16+ seconds")
    widget.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
