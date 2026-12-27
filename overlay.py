"""
悬浮窗模块 - 显示解答结果
"""
import json
import logging
import os

from PyQt5.QtCore import Qt, pyqtSignal, QTimer
from PyQt5.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPushButton, QApplication
)
from PyQt5.QtGui import QFont, QColor, QPainter, QBrush

from config import OVERLAY_POSITION, EXCLUDE_OVERLAY_FROM_CAPTURE
from window_target import exclude_window_from_capture

POSITION_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "overlay_position.json"
)

logger = logging.getLogger(__name__)

# 悬浮窗内容区尺寸与字号（横向加宽，方便完整显示选项内容）
CONTENT_MIN_WIDTH = 900
CONTENT_MAX_WIDTH = 1180
CASE_CONTENT_MAX_WIDTH = 1300
DETAIL_FONT_PT = 12
LONG_FONT_PT = 14
ANSWER_CONTENT_FONT_PT = 16


class AnswerOverlay(QWidget):
    """
    半透明悬浮窗，显示答案、解析和状态信息。
    按住左键拖动可移动位置，松手后自动记住。
    """
    _show_answer_signal = pyqtSignal(dict)
    _show_answers_signal = pyqtSignal(list)
    _show_message_signal = pyqtSignal(str)
    _update_status_signal = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        # 必须开启才能实现半透明效果
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        # 展示答案时不要抢走浏览器焦点，避免自动扫描因前台窗口切换而暂停
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setToolTip("按住鼠标左键拖动可移动悬浮窗")

        # 圆角半径
        self._border_radius = 12
        self._drag_offset = None

        # 布局
        layout = QVBoxLayout()
        layout.setContentsMargins(20, 15, 20, 15)

        self.answer_label = QLabel("准备就绪")
        self.answer_label.setFont(QFont("Microsoft YaHei", 24, QFont.Bold))
        self.answer_label.setStyleSheet("color: #00FF88; background: transparent;")
        self.answer_label.setAlignment(Qt.AlignCenter)

        self.alternatives_label = QLabel("")
        self.alternatives_label.setFont(QFont("Microsoft YaHei", DETAIL_FONT_PT, QFont.Bold))
        self.alternatives_label.setStyleSheet(
            "color: #FF5A5A; background: transparent;"
        )
        self.alternatives_label.setWordWrap(True)
        self.alternatives_label.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.alternatives_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.alternatives_label.hide()

        self.detail_label = QLabel("")
        self.detail_label.setFont(QFont("Microsoft YaHei", DETAIL_FONT_PT))
        self.detail_label.setStyleSheet("color: #FFFFFF; background: transparent;")
        self.detail_label.setWordWrap(True)
        self.detail_label.setMinimumWidth(CONTENT_MIN_WIDTH)
        self.detail_label.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.detail_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        self.status_label = QLabel("状态：等待扫描")
        self.status_label.setFont(QFont("Microsoft YaHei", 9))
        self.status_label.setStyleSheet("color: #AAAAAA; background: transparent;")
        self.status_label.setWordWrap(True)
        self.status_label.setMaximumWidth(CONTENT_MAX_WIDTH)

        self.task_label = QLabel("")
        self.task_label.setFont(QFont("Microsoft YaHei", 10))
        self.task_label.setStyleSheet("color: #9BD7FF; background: transparent;")
        self.task_label.setWordWrap(True)
        self.task_label.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.task_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.task_label.hide()

        # 让鼠标事件穿透标签，整块悬浮窗都可以拖动
        for label in (
            self.task_label, self.answer_label, self.alternatives_label,
            self.detail_label, self.status_label
        ):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        # 临时状态提示几秒后恢复成运行统计（不动答案/解析）
        self._last_status = "状态：等待扫描"
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._restore_status)

        # 案例页专用：复制提问模板/最终判断、复制分析/缺口
        self._last_reply_text = ""
        self._last_analysis_text = ""
        self.copy_bar = QWidget()
        self.copy_bar.setStyleSheet("background: transparent;")
        copy_layout = QHBoxLayout(self.copy_bar)
        copy_layout.setContentsMargins(0, 0, 0, 0)
        copy_layout.setSpacing(8)
        self.copy_reply_button = QPushButton("复制提问模板")
        self.copy_analysis_button = QPushButton("复制分析/追问")
        for button in (self.copy_reply_button, self.copy_analysis_button):
            button.setFont(QFont("Microsoft YaHei", 9))
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                "QPushButton { color: #00FF88; background: rgba(0,0,0,90); "
                "border: 1px solid #00FF88; border-radius: 4px; "
                "padding: 3px 10px; }"
                "QPushButton:hover { background: rgba(0,255,136,40); }"
                "QPushButton:pressed { background: rgba(0,255,136,80); }"
            )
            copy_layout.addWidget(button)
        copy_layout.addStretch(1)
        self.copy_reply_button.clicked.connect(self._copy_reply)
        self.copy_analysis_button.clicked.connect(self._copy_analysis)
        self.copy_bar.hide()

        layout.addWidget(self.task_label)
        layout.addWidget(self.answer_label)
        layout.addWidget(self.alternatives_label)
        layout.addWidget(self.detail_label)
        layout.addWidget(self.copy_bar)
        layout.addWidget(self.status_label)
        self.setLayout(layout)

        # 连接信号（包一层异常保护，避免一次 UI 异常导致整个程序退出）
        self._show_answer_signal.connect(self._safe_do_show_answer)
        self._show_answers_signal.connect(self._safe_do_show_answers)
        self._show_message_signal.connect(self._safe_do_show_message)
        self._update_status_signal.connect(self._safe_do_update_status)

        self.adjustSize()
        self._move_to_initial_position()
        self._ensure_visible()
        self.show()

    def showEvent(self, event):
        super().showEvent(event)
        if EXCLUDE_OVERLAY_FROM_CAPTURE:
            exclude_window_from_capture(int(self.winId()))

    def _ensure_visible(self):
        """内容变长或显示器变化后，把悬浮窗拉回当前屏幕的可见范围。"""
        app = QApplication.instance()
        if app is None:
            return
        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        left = geometry.x()
        top = geometry.y()
        right = left + geometry.width()
        bottom = top + geometry.height()

        x, y = self.x(), self.y()
        new_x, new_y = x, y
        if x + self.width() > right:
            new_x = right - self.width()
        if new_x < left:
            new_x = left
        if y + self.height() > bottom:
            new_y = bottom - self.height()
        if new_y < top:
            new_y = top
        if (new_x, new_y) != (x, y):
            self.move(new_x, new_y)

    def _move_to_initial_position(self):
        """优先使用上次拖动记住的位置，否则用配置里的预设位置。"""
        saved = self._load_position()
        if saved is not None:
            self.move(*saved)
            return

        screen_geometry = QApplication.primaryScreen().availableGeometry()
        preset = OVERLAY_POSITION if isinstance(OVERLAY_POSITION, str) else ""
        preset = preset.strip().lower()

        if isinstance(OVERLAY_POSITION, dict):
            x = int(OVERLAY_POSITION.get("x", screen_geometry.x()))
            y = int(OVERLAY_POSITION.get("y", screen_geometry.y()))
        elif preset == "top-left":
            x, y = screen_geometry.x() + 40, screen_geometry.y() + 40
        elif preset == "top-right":
            x = screen_geometry.x() + screen_geometry.width() - self.width() - 50
            y = screen_geometry.y() + 40
        elif preset == "bottom-left":
            x, y = screen_geometry.x() + 40, screen_geometry.y() + screen_geometry.height() - self.height() - 60
        elif preset == "center":
            x = screen_geometry.x() + (screen_geometry.width() - self.width()) // 2
            y = screen_geometry.y() + (screen_geometry.height() - self.height()) // 2
        else:  # bottom-right（默认）
            x = screen_geometry.x() + screen_geometry.width() - self.width() - 50
            y = screen_geometry.y() + screen_geometry.height() - self.height() - 100
        self.move(x, y)

    def _load_position(self):
        try:
            with open(POSITION_FILE, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return int(data["x"]), int(data["y"])
        except (FileNotFoundError, OSError, ValueError, KeyError, TypeError):
            return None

    def _save_position(self):
        try:
            with open(POSITION_FILE, "w", encoding="utf-8") as handle:
                json.dump({"x": self.x(), "y": self.y()}, handle, indent=2)
        except OSError:
            pass

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.unsetCursor()
            self._save_position()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        """绘制圆角半透明背景"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QBrush(QColor(0, 0, 0, 180)))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(self.rect(), self._border_radius, self._border_radius)

    def show_answer(self, answer_data: dict):
        """显示答案（线程安全）"""
        self._show_answer_signal.emit(answer_data)

    def _safe_do_show_answer(self, answer_data: dict):
        try:
            self._do_show_answer(answer_data)
        except Exception:
            logger.exception("显示答案失败")

    def _safe_do_show_answers(self, items: list):
        try:
            self._do_show_answers(items)
        except Exception:
            logger.exception("显示多题答案失败")

    def _safe_do_show_message(self, message: str):
        try:
            self._do_show_message(message)
        except Exception:
            logger.exception("显示状态消息失败")

    def _safe_do_update_status(self, status: str):
        try:
            self._do_update_status(status)
        except Exception:
            logger.exception("更新状态失败")

    def _do_show_answer(self, answer_data: dict):
        answer = answer_data.get("answer", "?")
        answer_text = str(answer_data.get("answer_display") or answer)
        detail = answer_data.get("detail", "")
        source = answer_data.get("source", "")
        question_type = answer_data.get("question_type", "")
        case_stage = answer_data.get("case_stage", "collecting")
        case_round = answer_data.get("case_round")
        case_total = answer_data.get("case_total")
        case_round_role = answer_data.get("case_round_role")
        final_task = str(answer_data.get("final_task") or "").strip()
        has_option_content = bool(answer_data.get("answer_has_content"))
        is_long = (
            question_type in ("open_ended", "case_collab")
            or len(answer_text) > 60
            or has_option_content
        )

        if is_long:
            content_font = LONG_FONT_PT
            content_weight = QFont.Normal
            if has_option_content and question_type not in (
                "open_ended", "case_collab"
            ):
                content_font = ANSWER_CONTENT_FONT_PT
                content_weight = QFont.Bold
            self.answer_label.setFont(
                QFont("Microsoft YaHei", content_font, content_weight)
            )
            self.answer_label.setWordWrap(True)
            self.answer_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.answer_label.setMinimumWidth(CONTENT_MIN_WIDTH)
            self.answer_label.setMaximumWidth(CONTENT_MAX_WIDTH)
            if question_type == "case_collab":
                if case_round and case_total:
                    round_suffix = f"（第{case_round}/{case_total}轮"
                    if case_round_role:
                        round_suffix += f"·{case_round_role}"
                    round_suffix += "）"
                else:
                    round_suffix = "（轮次未识别）"
                if case_stage == "final":
                    prefix = f"【最终判断】{round_suffix}\n"
                else:
                    prefix = f"【本轮提问模板】{round_suffix}\n"
            elif question_type == "open_ended":
                prefix = "参考作答：\n"
            else:
                prefix = "答案："
        else:
            self.answer_label.setFont(QFont("Microsoft YaHei", 24, QFont.Bold))
            self.answer_label.setWordWrap(False)
            self.answer_label.setAlignment(Qt.AlignCenter)
            self.answer_label.setMinimumWidth(0)
            self.answer_label.setMaximumWidth(16777215)
            prefix = "答案："

        self.answer_label.setText(f"{prefix}{answer_text}")
        is_case = question_type == "case_collab"
        content_max_width = (
            CASE_CONTENT_MAX_WIDTH if is_case else CONTENT_MAX_WIDTH
        )
        alternative_options = answer_data.get("alternative_options") or []
        if alternative_options and not is_case:
            self.alternatives_label.setText(
                "可能是（未选中）：\n" + "\n".join(
                    str(line) for line in alternative_options
                )
            )
            self.alternatives_label.setMaximumWidth(content_max_width)
            self.alternatives_label.show()
        else:
            self.alternatives_label.clear()
            self.alternatives_label.hide()
        self.detail_label.setMaximumWidth(content_max_width)
        self.task_label.setMaximumWidth(content_max_width)
        self.status_label.setMaximumWidth(content_max_width)
        if is_case:
            self.answer_label.setMaximumWidth(CASE_CONTENT_MAX_WIDTH)
        if is_case:
            if final_task:
                self.task_label.setText(f"【最终任务】{final_task}")
            else:
                self.task_label.setText(
                    "【最终任务未识别】请确认左侧“你需要回答”在截取范围内。"
                )
            self.task_label.show()
            self._last_reply_text = answer_text.strip()
            self._last_analysis_text = str(detail or "").strip()
            self.copy_bar.setVisible(True)
            if case_stage == "final":
                self.copy_reply_button.setText("复制最终判断")
                self.copy_analysis_button.hide()
            else:
                self.copy_reply_button.setText("复制提问模板")
                self.copy_analysis_button.setText("复制分析/追问")
                self.copy_analysis_button.setVisible(
                    bool(self._last_analysis_text)
                )
        else:
            self.task_label.hide()
            self.copy_bar.setVisible(False)

        option_lines = answer_data.get("selected_option_lines") or []
        detail_parts = []
        if option_lines and not has_option_content:
            detail_parts.append("；".join(str(line) for line in option_lines))
        if question_type == "case_collab":
            if detail:
                detail_parts.append(str(detail))
        elif detail:
            if source:
                detail_parts.append(f"[{source}] 解析：{detail}")
            else:
                detail_parts.append(f"解析：{detail}")
        self.detail_label.setText("\n".join(detail_parts))
        # 自动调整窗口大小以适应内容；答案解析不自动清空，保留到下一题
        self.adjustSize()
        self._ensure_visible()

    def show_answers(self, items: list):
        """显示多道题的答案（线程安全）。"""
        if not items:
            return
        if len(items) == 1:
            self.show_answer(items[0])
            return
        self._show_answers_signal.emit(items)

    def _do_show_answers(self, items: list):
        chunks = []
        for index, item in enumerate(items, 1):
            answer = str(item.get("answer", "?")).strip()
            answer_text = str(item.get("answer_display") or answer).strip()
            detail = str(item.get("detail", "")).strip()
            question_type = item.get("question_type", "")
            stem = " ".join(str(item.get("question", "")).split())
            if len(stem) > 28:
                stem = stem[:28] + "…"
            header = f"第{index}题：{stem}" if stem else f"第{index}题"

            if question_type == "open_ended" or len(answer_text) > 60:
                chunk = f"{header}\n参考作答：\n{answer_text}"
            else:
                chunk = f"{header}\n答案：{answer_text}"
            option_lines = item.get("selected_option_lines") or []
            if option_lines and not item.get("answer_has_content"):
                chunk += "\n" + "；".join(
                    str(line) for line in option_lines
                )
            if detail:
                chunk += f"\n解析：{detail}"
            chunks.append(chunk)

        self.answer_label.setFont(QFont("Microsoft YaHei", LONG_FONT_PT))
        self.answer_label.setWordWrap(True)
        self.answer_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.answer_label.setMinimumWidth(CONTENT_MIN_WIDTH)
        self.answer_label.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.answer_label.setText("\n\n".join(chunks))
        self.detail_label.setText(f"共 {len(items)} 题 | 答案仅供参考")
        self.alternatives_label.clear()
        self.alternatives_label.hide()
        self.detail_label.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.task_label.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.status_label.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.task_label.hide()
        self.copy_bar.hide()
        self.adjustSize()
        self._ensure_visible()

    def show_message(self, message: str):
        """显示临时消息（线程安全）"""
        self._show_message_signal.emit(message)

    def _copy_reply(self):
        if not self._last_reply_text:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._last_reply_text)
            self.show_message("已复制到剪贴板 ✓")

    def _copy_analysis(self):
        if not self._last_analysis_text:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._last_analysis_text)
            self.show_message("已复制到剪贴板 ✓")

    def _restore_status(self):
        self.status_label.setText(self._last_status)
        self.adjustSize()
        self._ensure_visible()

    def _do_show_message(self, message: str):
        # 临时状态放到最下面的状态栏，避免覆盖答案解析
        self.status_label.setText(message)
        self.adjustSize()
        self._ensure_visible()
        self._status_timer.start(3000)

    def update_status(self, status: str):
        """更新状态栏（线程安全）"""
        self._update_status_signal.emit(status)

    def _do_update_status(self, status: str):
        self._last_status = status
        self.status_label.setText(status)
