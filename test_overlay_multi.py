"""验证多题答案在悬浮窗中的排版。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication

import overlay


def main() -> int:
    overlay.POSITION_FILE = os.path.abspath("test_overlay_position.json")
    if os.path.exists(overlay.POSITION_FILE):
        os.remove(overlay.POSITION_FILE)

    app = QApplication([])
    widget = overlay.AnswerOverlay()
    widget.show_answers([
        {
            "question": "下列哪一项属于可再生能源？",
            "answer": "B",
            "detail": "风能属于可再生能源。",
            "source": "DeepSeek",
            "question_type": "choice",
        },
        {
            "question": "中国的首都是哪座城市？",
            "answer": "B",
            "detail": "首都是北京。",
            "source": "DeepSeek",
            "question_type": "choice",
        },
        {
            "question": "请简述风能作为可再生能源的两个优点。",
            "answer": "1. 清洁环保。\n2. 资源丰富且可再生。",
            "detail": "",
            "source": "DeepSeek",
            "question_type": "open_ended",
        },
    ])
    app.processEvents()
    text = widget.answer_label.text()
    print("contains question 1:", "第1题" in text)
    print("contains question 2:", "第2题" in text)
    print("contains question 3:", "第3题" in text)
    print("wordwrap:", widget.answer_label.wordWrap())
    print("font point size:", widget.answer_label.font().pointSize())
    print("window size:", widget.width(), widget.height())
    print(text)
    widget.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
