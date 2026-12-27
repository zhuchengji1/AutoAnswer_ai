"""用 Qt 合成鼠标事件验证悬浮窗拖动与位置保存。"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QEvent, QPointF, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import QApplication

import overlay

TEST_POSITION_FILE = os.path.abspath("test_overlay_position.json")


def main() -> int:
    if os.path.exists(TEST_POSITION_FILE):
        os.remove(TEST_POSITION_FILE)
    overlay.POSITION_FILE = TEST_POSITION_FILE

    app = QApplication([])
    widget = overlay.AnswerOverlay()
    app.processEvents()

    start = widget.frameGeometry().topLeft()
    start_x, start_y = start.x(), start.y()
    print("initial position:", start_x, start_y)

    local = QPointF(50, 50)
    global_start = QPointF(widget.mapToGlobal(local.toPoint()))
    press = QMouseEvent(
        QEvent.MouseButtonPress, local, local, global_start,
        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
    )
    QApplication.sendEvent(widget, press)

    dx, dy = 120, 60
    local_end = QPointF(local.x() + dx, local.y() + dy)
    global_end = QPointF(global_start.x() + dx, global_start.y() + dy)
    move = QMouseEvent(
        QEvent.MouseMove, local_end, local_end, global_end,
        Qt.NoButton, Qt.LeftButton, Qt.NoModifier,
    )
    QApplication.sendEvent(widget, move)

    release = QMouseEvent(
        QEvent.MouseButtonRelease, local_end, local_end, global_end,
        Qt.LeftButton, Qt.NoButton, Qt.NoModifier,
    )
    QApplication.sendEvent(widget, release)
    app.processEvents()

    end = widget.frameGeometry().topLeft()
    print("final position:", end.x(), end.y())
    expected = (start_x + dx, start_y + dy)
    print("expected:", expected)
    print("saved file exists:", os.path.exists(TEST_POSITION_FILE))
    if os.path.exists(TEST_POSITION_FILE):
        with open(TEST_POSITION_FILE, encoding="utf-8") as handle:
            print("saved content:", handle.read().replace("\n", " "))
    widget.close()
    os.remove(TEST_POSITION_FILE)
    return 0 if (end.x(), end.y()) == expected else 1


if __name__ == "__main__":
    raise SystemExit(main())
