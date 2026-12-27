"""验证主观题长答案在悬浮窗中的换行与窗口尺寸。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication

import overlay

LONG_ANSWER = (
    "1. 清洁环保，运行过程不消耗燃料、不排放二氧化碳和污染物，"
    "有助于减少温室气体排放和改善空气质量。\n"
    "2. 资源丰富且可再生，风能来自自然大气运动，取之不尽、用之不竭，"
    "分布广泛，可减少对化石能源的依赖，提高能源供应的可持续性。"
)


def main() -> int:
    overlay.POSITION_FILE = os.path.abspath("test_overlay_position.json")
    if os.path.exists(overlay.POSITION_FILE):
        os.remove(overlay.POSITION_FILE)

    app = QApplication([])
    widget = overlay.AnswerOverlay()
    widget._do_show_answer({
        "answer": LONG_ANSWER,
        "detail": "",
        "source": "DeepSeek",
        "question_type": "open_ended",
    })
    app.processEvents()
    print("long label wordwrap:", widget.answer_label.wordWrap())
    print("long font point size:", widget.answer_label.font().pointSize())
    print("long window size:", widget.width(), widget.height())
    print("long label size:", widget.answer_label.width(), widget.answer_label.height())

    widget._do_show_answer({
        "answer": "B",
        "detail": "风能是可再生能源。",
        "source": "DeepSeek",
        "question_type": "choice",
    })
    app.processEvents()
    print("short label wordwrap:", widget.answer_label.wordWrap())
    print("short font point size:", widget.answer_label.font().pointSize())
    print("short window size:", widget.width(), widget.height())
    print("short label size:", widget.answer_label.width(), widget.answer_label.height())

    widget.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
