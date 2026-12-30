"""
主程序 - 基于RapidOCR的屏幕截图答题辅助工具
改进：完善依赖检查、修复线程安全、更健壮的错误处理
"""

import sys
import os
import re
import json
import time
import logging
import difflib
import faulthandler
import tempfile
from collections import Counter
from typing import Optional, Dict, List, Tuple

# 先加载 onnxruntime。Windows + Python 3.14 下，若先导入 PyQt5 再导入
# onnxruntime，会在导入 onnxruntime 时发生访问冲突（进程直接崩溃）。
try:
    import onnxruntime  # noqa: F401  pylint: disable=unused-import
except ImportError:
    pass

# 在创建 Qt 窗口前声明 DPI 感知，保证窗口坐标与 mss 截屏像素一致
from window_target import enable_dpi_awareness
enable_dpi_awareness()

# 脚本所在目录，用于定位同目录下的文件
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REGION_JSON = os.path.join(BASE_DIR, "capture_region.json")
WINDOW_TARGET_JSON = os.path.join(BASE_DIR, "window_target.json")
REGION_SELECTOR_SCRIPT = os.path.join(BASE_DIR, "region_selector.py")
LOG_FILE = os.path.join(BASE_DIR, "main.log")
CRASH_FILE = os.path.join(BASE_DIR, "crash.log")

# 配置日志：同时写控制台和 main.log，便于出问题时排查
log_handlers = [logging.StreamHandler()]
try:
    log_handlers.append(logging.FileHandler(LOG_FILE, encoding="utf-8"))
except OSError:
    pass
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=log_handlers
)
logger = logging.getLogger(__name__)

# 原生崩溃（访问冲突等）写入 crash.log
try:
    _crash_stream = open(CRASH_FILE, "a", encoding="utf-8")
    faulthandler.enable(file=_crash_stream, all_threads=True)
except Exception:
    _crash_stream = None


def _log_uncaught_exception(exc_type, exc_value, exc_tb):
    logger.error("未捕获异常", exc_info=(exc_type, exc_value, exc_tb))
    sys.__excepthook__(exc_type, exc_value, exc_tb)


sys.excepthook = _log_uncaught_exception


def pretty_hotkey(hotkey: str) -> str:
    """把 'ctrl+alt+b' 显示成 'Ctrl + Alt + B'，用于提示和日志。"""
    return " + ".join(part.strip().upper() for part in hotkey.split("+"))


_MOUSE_BUTTON_LABELS = {
    "middle": "鼠标中键",
    "x1": "鼠标X1侧键",
    "x2": "鼠标X2侧键",
}


def mouse_capture_label() -> str:
    labels = [
        _MOUSE_BUTTON_LABELS.get(str(button).lower(), str(button))
        for button in MOUSE_CAPTURE_BUTTONS
        if str(button).lower() in _MOUSE_BUTTON_LABELS
    ]
    return " / ".join(labels) if labels else "鼠标侧键"


def extract_case_task(question_text: str) -> str:
    """从左侧题目文字里提取“你需要回答”这一段最终任务。"""
    if not question_text:
        return ""
    pattern = (
        r'(?m)^\s*(?:你需要回答|需要回答|你需要做的|你的任务|'
        r'你需要完成|任务要求|作答要求|你需要输出)\s*[:：]?\s*(.*)'
    )
    match = re.search(pattern, question_text, re.DOTALL)
    if not match:
        return ""
    task = re.sub(r'^[:：\s]+', '', match.group(1)).strip()
    return task[:800]


def parse_case_round(*texts: str) -> Tuple[Optional[int], Optional[int]]:
    """从案例页 OCR 文字里解析“第4轮/共5轮”这类进度。"""
    combined = "\n".join(text or "" for text in texts)
    patterns = [
        r'第\s*(\d{1,2})\s*轮\s*[/／]\s*(?:共\s*)?(\d{1,2})\s*轮',
        r'第\s*(\d{1,2})\s*轮[^\n\d]{0,6}?共\s*(\d{1,2})\s*轮',
        r'第\s*(\d{1,2})\s*[/／]\s*(?:共\s*)?(\d{1,2})\s*轮',
    ]
    for pattern in patterns:
        match = re.search(pattern, combined)
        if match:
            current, total = int(match.group(1)), int(match.group(2))
            if 0 < current <= total:
                return current, total
    current_match = re.search(r'第\s*(\d{1,2})\s*轮', combined)
    total_match = re.search(r'共\s*(\d{1,2})\s*轮', combined)
    if current_match and total_match:
        current, total = int(current_match.group(1)), int(total_match.group(1))
        if 0 < current <= total:
            return current, total
    return None, None


def looks_like_case_page_text(text: str) -> bool:
    """粗判断是否是“左侧你需要回答 + 中间AI协作区”的案例页。
    用于普通连续扫描时跳过案例页，避免把整页案例误当成一道主观题。"""
    if not text:
        return False
    return "你需要回答" in text and any(
        marker in text
        for marker in ("AI协作区", "AI 协作区", "当前初步观点")
    )


def check_dependencies():
    """检查所有必要的依赖"""
    missing = []

    # 核心依赖（RapidOCR替代PaddleOCR）
    core_deps = {
        'PyQt5': 'PyQt5',
        'mss': 'mss',
        'PIL': 'Pillow',
        'keyboard': 'keyboard',
        'rapidocr_onnxruntime': 'rapidocr_onnxruntime',
    }

    for module, package in core_deps.items():
        try:
            __import__(module)
            logger.debug(f"✓ {package}")
        except ImportError:
            missing.append(package)
            logger.warning(f"✗ {package} 未安装")

    if missing:
        print("\n" + "=" * 50)
        print("⚠️  缺少必要的依赖包")
        print("=" * 50)
        print("\n请运行以下命令安装：")
        print(f"  pip install {' '.join(missing)}")
        print("\n或一次性安装所有依赖：")
        print("  pip install PyQt5 mss Pillow keyboard rapidocr_onnxruntime")
        print("=" * 50)

        input("\n按回车退出...")
        sys.exit(1)

    logger.info("✓ 所有依赖检查通过")


# 延迟导入（依赖检查后）
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QThread, pyqtSignal, QObject

from config import (
    CAPTURE_REGION, HOTKEY_SELECT, HOTKEY_PAUSE,
    HOTKEY_CAPTURE, HOTKEY_CASE, HOTKEY_SELECT_WINDOW, HOTKEY_EXIT,
    MOUSE_CAPTURE_ENABLED, MOUSE_CAPTURE_BUTTONS,
    SCAN_INTERVAL, SINGLE_QUESTION_MODE, DEDUPE_SIMILARITY,
    DIRECT_SCREENSHOT_MODE,
    IMAGE_DEDUPE_ENABLED, IMAGE_DEDUPE_SIMILARITY,
    IMAGE_DEDUPE_PIXEL_TOLERANCE, IMAGE_DEDUPE_MAX_IMAGES,
    AUTO_START_SCANNING, SCAN_ONLY_WHEN_TARGET_FOREGROUND, CASE_PANEL_RATIOS,
    SAME_QUESTION_MAX_SAMPLES, SAME_QUESTION_SAMPLE_TEMPERATURES,
    AI_PROVIDER_MODE,
    CHATGPT_WEB_CDP_URL, CHATGPT_WEB_CHAT_URL, CHATGPT_WEB_TIMEOUT,
    CHATGPT_WEB_RETRY_COOLDOWN, CHATGPT_WEB_CDP_TIMEOUT,
    CHATGPT_WEB_NEW_CHAT, CHATGPT_WEB_AUTO_LAUNCH_EDGE,
    CHATGPT_WEB_CONVERSATION_URL,
    DEEPSEEK_WEB_CHAT_URL, DEEPSEEK_WEB_TIMEOUT,
    DEEPSEEK_WEB_NEW_CHAT
)
from overlay import AnswerOverlay
from ocr_engine import OCREngine
from ai_solver import DeepSeekSolver, AI_ANSWER_SOURCES
from image_dedupe import ImageDeduper
from mouse_hotkeys import MouseButtonHook
from chatgpt_browser import ensure_chatgpt_browser
from chatgpt_web import ChatGPTWebClient
from deepseek_web import DeepSeekWebClient
from llm_providers import (
    MODE_DEEPSEEK, MODE_CHATGPT_WEB_ONLY, MODE_CHATGPT_WEB_FIRST,
    normalize_provider_mode, provider_mode_label,
)
from window_target import (
    get_foreground_window, get_window_region, get_window_title,
    is_bindable_window, is_own_process_window, load_target_file,
    save_target_file,
)
from option_labels import option_lines_for_labels
from case_memory import (
    clear_state as clear_case_state,
    previous_state_for as previous_case_state,
    save_state as save_case_state,
)


class HotkeyHandler(QObject):
    """处理热键回调，通过信号确保 UI 调用线程安全"""
    select_region_signal = pyqtSignal()
    select_window_signal = pyqtSignal()
    toggle_pause_signal = pyqtSignal()
    capture_signal = pyqtSignal()
    case_signal = pyqtSignal()
    exit_signal = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mouse_hook = None

    def setup_hotkeys(self):
        try:
            import keyboard
            keyboard.add_hotkey(HOTKEY_SELECT, lambda: self.select_region_signal.emit(), suppress=True)
            keyboard.add_hotkey(HOTKEY_SELECT_WINDOW, lambda: self.select_window_signal.emit(), suppress=True)
            keyboard.add_hotkey(HOTKEY_PAUSE, lambda: self.toggle_pause_signal.emit(), suppress=True)
            keyboard.add_hotkey(HOTKEY_CAPTURE, lambda: self.capture_signal.emit(), suppress=True)
            keyboard.add_hotkey(HOTKEY_CASE, lambda: self.case_signal.emit(), suppress=True)
            keyboard.add_hotkey(HOTKEY_EXIT, lambda: self.exit_signal.emit(), suppress=True)
            logger.info(
                "热键已注册: %s, %s, %s, %s, %s, %s",
                HOTKEY_SELECT, HOTKEY_SELECT_WINDOW, HOTKEY_PAUSE,
                HOTKEY_CAPTURE, HOTKEY_CASE, HOTKEY_EXIT,
            )
        except Exception as e:
            logger.error(f"热键注册失败: {e}")
        self._setup_mouse_hook()

    def _setup_mouse_hook(self):
        if not MOUSE_CAPTURE_ENABLED:
            return
        try:
            hook = MouseButtonHook(
                on_trigger=lambda: self.capture_signal.emit(),
                buttons=MOUSE_CAPTURE_BUTTONS,
            )
            if hook.start():
                self.mouse_hook = hook
                logger.info(
                    "鼠标按键已注册: %s（手动提交一次；按键会被拦截，"
                    "不触发浏览器默认行为）",
                    ", ".join(MOUSE_CAPTURE_BUTTONS),
                )
            else:
                logger.warning(
                    "鼠标按键注册失败: %s", hook.last_error or "未知原因"
                )
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("鼠标按键注册异常: %s", exc)

    def stop_mouse_hook(self):
        if self.mouse_hook is not None:
            try:
                self.mouse_hook.stop()
            except Exception:  # pylint: disable=broad-except
                pass
            self.mouse_hook = None

    def stop(self):
        self.stop_mouse_hook()


class CaptureThread(QThread):
    """屏幕捕获线程"""
    result_signal = pyqtSignal(dict)
    answers_signal = pyqtSignal(list)
    status_signal = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.running = True
        self.paused = True if DIRECT_SCREENSHOT_MODE else not AUTO_START_SCANNING
        self.single_shot = False
        self.case_shot = False
        self.sct = None
        self.case_auto_resume = False
        self.case_resume_title = ""
        self.last_case_round = None
        self.last_case_task = ""
        self._foreground_skip_logged = False

        # OCR和AI将在run中初始化
        self.ocr = None
        self.ai = None

        # 加载捕获区域
        self.region = self._load_region()

        # 窗口模式：绑定后截取目标窗口客户区；0 表示使用区域模式
        self.target_hwnd = load_target_file(WINDOW_TARGET_JSON)
        self.target_title = get_window_title(self.target_hwnd) if self.target_hwnd else ""
        self._missing_window_logged = False

        # 状态变量
        self.last_text = ""
        self.answer_cache: Dict[str, Dict] = {}
        self.case_cache: Dict[str, Dict] = {}
        # 同一道题的多次采样：锚点 -> 样本列表 / 汇总结果
        self.answer_samples: Dict[str, List[Dict]] = {}
        self.answer_final: Dict[str, Dict] = {}
        self.image_deduper = ImageDeduper(
            threshold=IMAGE_DEDUPE_SIMILARITY,
            pixel_tolerance=IMAGE_DEDUPE_PIXEL_TOLERANCE,
            max_images=IMAGE_DEDUPE_MAX_IMAGES,
        )
        self.api_count = 0
        self.hit_count = 0
        self.start_time = time.time()

    def _load_region(self) -> Dict:
        """加载捕获区域配置"""
        try:
            with open(REGION_JSON, "r", encoding="utf-8") as f:
                region = json.load(f)
                logger.info(f"已加载捕获区域: {region}")
                return region
        except FileNotFoundError:
            logger.info(f"使用默认捕获区域: {CAPTURE_REGION}")
            return CAPTURE_REGION
        except Exception as e:
            logger.error(f"加载区域配置失败: {e}")
            return CAPTURE_REGION

    def _scope_description(self) -> str:
        if self.target_hwnd:
            return f"窗口: {self.target_title or '(无标题)'}"
        return f"区域: {self.region}"

    def _target_window_ready(self) -> bool:
        """窗口模式下，目标窗口不在前台时跳过截图，避免误识别其他窗口。"""
        if not self.target_hwnd or not SCAN_ONLY_WHEN_TARGET_FOREGROUND:
            return True
        foreground = get_foreground_window()
        if foreground != self.target_hwnd and not is_own_process_window(foreground):
            if not self._foreground_skip_logged:
                self._foreground_skip_logged = True
                logger.info(
                    "目标窗口不在前台（前台 hwnd=%s），暂停自动截图",
                    foreground,
                )
                self.status_signal.emit(
                    "测试窗口不在最前面，已暂停自动截图；切回该窗口后自动恢复"
                )
            return False
        if self._foreground_skip_logged:
            self._foreground_skip_logged = False
            logger.info("目标窗口已回到前台，恢复自动截图")
        return True

    def _current_region(self) -> Optional[Dict]:
        """窗口模式下实时获取目标窗口客户区；区域模式直接返回固定区域。"""
        if not self.target_hwnd:
            return self.region

        region = get_window_region(self.target_hwnd)
        if region is None:
            if not self._missing_window_logged:
                logger.warning(
                    "目标窗口当前不可用（已关闭、最小化或被隐藏）: %s",
                    self.target_title or "(无标题)",
                )
                self._missing_window_logged = True
            return None

        if self._missing_window_logged:
            logger.info("目标窗口已恢复: %s", self.target_title or "(无标题)")
            self._missing_window_logged = False
        return region

    def run(self):
        """线程主循环"""
        try:
            import mss
            self.sct = mss.MSS()

            # 在运行线程中初始化引擎（避免构造时阻塞信号连接）
            if not DIRECT_SCREENSHOT_MODE:
                self.ocr = self._init_ocr_engine()
                if self.ocr is None:
                    logger.error("OCR引擎初始化失败，线程终止")
                    return
            else:
                self.ocr = None

            self.ai = self._init_ai_solver()
            if self.ai is None:
                logger.error("AI解题器初始化失败，线程终止")
                return

            if DIRECT_SCREENSHOT_MODE:
                sampling_banner = "不适用（每次鼠标侧键都直接上传一张原图）"
            else:
                sampling_banner = (
                    "每题 1 次，只上传一次截图"
                    if int(SAME_QUESTION_MAX_SAMPLES) <= 1
                    else f"最多 {SAME_QUESTION_MAX_SAMPLES} 次，"
                         f"第 {SAME_QUESTION_MAX_SAMPLES} 次汇总"
                )
            manual_label = mouse_capture_label()
            if DIRECT_SCREENSHOT_MODE:
                auto_scan_banner = (
                    f"关闭（直接截图模式仅手动：{manual_label}提交一次）"
                )
            elif AUTO_START_SCANNING:
                auto_scan_banner = "启动后自动开始"
            elif MOUSE_CAPTURE_ENABLED:
                auto_scan_banner = (
                    f"关闭（默认手动：{manual_label}识别一次；"
                    f"{pretty_hotkey(HOTKEY_PAUSE)} 可切换连续扫描）"
                )
            else:
                auto_scan_banner = (
                    f"关闭（先绑定题目窗口，再按 {pretty_hotkey(HOTKEY_PAUSE)} 开始）"
                )
            mouse_line = (
                f"\n鼠标手动触发: {manual_label} = 提交一次截图 ⚡"
                "（全局拦截，不触发浏览器默认鼠标行为）"
                if MOUSE_CAPTURE_ENABLED else ""
            )
            direct_line = (
                "\n截图直传模式: 是（不运行 OCR、不去水印、不做同题去重）"
                if DIRECT_SCREENSHOT_MODE else ""
            )
            logger.info(f"""
{'='*50}
🚀 AutoAnswer 自动答题助手已启动
{'='*50}
AI模式: {provider_mode_label(self.ai.provider_mode)}
识别范围: {self._scope_description()}
自动连续扫描: {auto_scan_banner}
同题采样: {sampling_banner}{mouse_line}{direct_line}
快捷键:
  • {pretty_hotkey(HOTKEY_SELECT)} = 框选屏幕区域
  • {pretty_hotkey(HOTKEY_SELECT_WINDOW)} = 绑定当前题目窗口（识别范围跟随该窗口）
  • {pretty_hotkey(HOTKEY_PAUSE)} = 开始/暂停连续扫描
  • {pretty_hotkey(HOTKEY_CAPTURE)} = 手动识别一次 ⚡
  • {pretty_hotkey(HOTKEY_CASE)} = 案例分析页（提问模板 / 最终判断）
  • {pretty_hotkey(HOTKEY_EXIT)} = 退出程序
{'='*50}
""")

            while self.running:
                if self.paused and self.case_auto_resume:
                    self._maybe_resume_after_case()
                if self.case_shot:
                    self.case_shot = False
                    if DIRECT_SCREENSHOT_MODE:
                        logger.info("直接截图模式不支持案例页，已忽略 Ctrl+Alt+C")
                    else:
                        try:
                            self._process_case_frame()
                        except Exception as e:
                            logger.error(f"处理案例页时出错: {e}")
                elif self.single_shot:
                    self.single_shot = False
                    try:
                        if DIRECT_SCREENSHOT_MODE:
                            self._process_screenshot_frame()
                        else:
                            self._process_frame()
                    except Exception as e:
                        logger.error(f"处理帧时出错: {e}")
                elif not self.paused and not DIRECT_SCREENSHOT_MODE:
                    try:
                        self._process_frame()
                    except Exception as e:
                        logger.error(f"处理帧时出错: {e}")
                time.sleep(SCAN_INTERVAL)

        except Exception as e:
            logger.error(f"捕获线程异常: {e}")
        finally:
            if self.sct:
                try:
                    self.sct.close()
                except:
                    pass

    def _init_ocr_engine(self) -> Optional[OCREngine]:
        """初始化OCR引擎（可能耗时，放在run中）"""
        try:
            logger.info("正在初始化OCR引擎...")
            engine = OCREngine(use_gpu=False, lang='ch', show_log=False)
            version_info = engine.get_version_info()
            logger.info(f"OCR引擎版本: {version_info}")
            return engine
        except Exception as e:
            logger.error(f"OCR引擎初始化失败: {e}")
            return None

    def _init_ai_solver(self) -> Optional[DeepSeekSolver]:
        """初始化AI解题器"""
        try:
            mode = normalize_provider_mode(AI_PROVIDER_MODE)
            logger.info("正在初始化AI解题器（模式：%s）...", mode)
            chatgpt_client = None
            if mode in (MODE_CHATGPT_WEB_ONLY, MODE_CHATGPT_WEB_FIRST):
                chatgpt_client = ChatGPTWebClient(
                    cdp_url=CHATGPT_WEB_CDP_URL,
                    chat_url=CHATGPT_WEB_CHAT_URL,
                    timeout=CHATGPT_WEB_TIMEOUT,
                    new_chat_per_session=CHATGPT_WEB_NEW_CHAT,
                    target_conversation_url=CHATGPT_WEB_CONVERSATION_URL,
                    cdp_timeout=CHATGPT_WEB_CDP_TIMEOUT,
                )
            deepseek_client = None
            if mode in (MODE_CHATGPT_WEB_FIRST, MODE_DEEPSEEK):
                deepseek_client = DeepSeekWebClient(
                    cdp_url=CHATGPT_WEB_CDP_URL,
                    chat_url=DEEPSEEK_WEB_CHAT_URL,
                    timeout=DEEPSEEK_WEB_TIMEOUT,
                    new_chat_per_session=DEEPSEEK_WEB_NEW_CHAT,
                    cdp_timeout=CHATGPT_WEB_CDP_TIMEOUT,
                )

            if CHATGPT_WEB_AUTO_LAUNCH_EDGE:
                start_url = (
                    DEEPSEEK_WEB_CHAT_URL
                    if mode == MODE_DEEPSEEK
                    else CHATGPT_WEB_CHAT_URL
                )
                try:
                    ensure_chatgpt_browser(
                        cdp_url=CHATGPT_WEB_CDP_URL,
                        chat_url=start_url,
                    )
                except Exception as exc:  # pylint: disable=broad-except
                    logger.warning(
                        "自动检查/启动网页调试 Edge 失败: %s", exc
                    )
                else:
                    # DeepSeek 只在用户明确选择备选（chatgpt_web_first）
                    # 或只用 DeepSeek（deepseek）时启动；默认的
                    # chatgpt_web_only 不会打开 DeepSeek 窗口。
                    if deepseek_client is not None and deepseek_client.ensure_tab():
                        if mode == MODE_CHATGPT_WEB_FIRST:
                            logger.info(
                                "已启用 DeepSeek 网页备选，请在调试 Edge 的"
                                "独立 DeepSeek 窗口登录一次"
                            )
                        elif mode == MODE_DEEPSEEK:
                            logger.info(
                                "DeepSeek 网页模式已启用，请在调试 Edge 的"
                                "独立 DeepSeek 窗口登录一次"
                            )

            solver = DeepSeekSolver(
                provider_mode=mode,
                chatgpt_web_client=chatgpt_client,
                deepseek_web_client=deepseek_client,
                provider_failure_cooldown=CHATGPT_WEB_RETRY_COOLDOWN,
            )
            logger.info(
                "AI解题器初始化完成（%s）",
                provider_mode_label(solver.provider_mode),
            )
            return solver
        except Exception as e:
            logger.error(f"AI解题器初始化失败: {e}")
            return None

    @staticmethod
    def _strip_volatile_ui_text(text: str) -> str:
        """Remove page clock/countdown lines that change during a scan.

        Some assessment pages put the current wall-clock time and a per-question
        countdown inside the same panel as the question. OCR includes those
        lines in ``question``; if they stay in the identity, the same question
        looks new on every frame and is uploaded repeatedly.
        """
        lines = []
        for line in str(text or "").splitlines():
            if "当前时间" in line and (
                "北京时间" in line
                or re.search(r"\d{1,2}:\d{2}:\d{2}", line)
            ):
                continue
            if re.fullmatch(
                r"\s*\d{1,4}\s*(?:s|秒)\s*", line, flags=re.IGNORECASE
            ):
                continue
            lines.append(line)
        return "\n".join(lines)

    @staticmethod
    def _question_key(result: Dict) -> str:
        options = result.get("options") or {}
        option_text = "\n".join(
            f"{key}:{options[key]}" for key in sorted(options)
        )
        question = CaptureThread._strip_volatile_ui_text(
            str(result.get("question", ""))
        )
        return f"{question}\n{option_text}"

    @staticmethod
    def _normalize_text(text: str) -> str:
        text = re.sub(r'\s+', '', text or '')
        text = re.sub(r'[^\w\u4e00-\u9fff]', '', text)
        return text.lower()

    def _is_similar_frame(self, signature: str) -> bool:
        if not self.last_text or not signature:
            return False
        similarity = difflib.SequenceMatcher(
            None, signature, self.last_text, autojunk=False
        ).ratio()
        if similarity >= DEDUPE_SIMILARITY:
            logger.debug(
                "画面文字基本未变（相似度 %.3f），跳过重复识别", similarity
            )
            return True
        return False

    @staticmethod
    def _answer_labels(answer_item: Dict) -> List[str]:
        return [
            label.upper()
            for label in re.findall(r'[A-Za-z]', str(answer_item.get("answer", "")))
        ]

    def _answer_display(self, answer_item: Dict, result: Dict) -> str:
        """把选项字母和选项文字一起显示；无字母选项用中文序号。"""
        answer = str(answer_item.get("answer", "?"))
        if result.get("question_type") not in (
            "single_choice", "multiple_choice", "choice"
        ):
            return answer
        options = result.get("options") or {}
        labels = self._answer_labels(answer_item)
        if not labels or not options:
            return answer
        if result.get("options_auto_labeled"):
            lines = option_lines_for_labels(labels, options)
            return "；".join(lines) if lines else answer
        option_order = sorted(options.keys())
        lines = []
        for label in sorted(
            labels, key=lambda item: option_order.index(item)
            if item in option_order else len(option_order)
        ):
            content = options.get(label, "")
            if content:
                lines.append(f"{label}. {content}")
        return "\n".join(lines) if lines else answer

    def _answer_has_option_content(self, answer_item: Dict, result: Dict) -> bool:
        return bool(
            result.get("question_type") in (
                "single_choice", "multiple_choice", "choice"
            )
            and result.get("options")
            and self._answer_labels(answer_item)
        )

    def _question_identity(self, result: Dict) -> str:
        """用 OCR 识别出的题目内容生成本此运行内的题目身份。

        题目上的序号/锚点可能因翻页或 OCR 噪声重复，也可能在同一页内
        指向新题；因此本程序按 OCR 题目正文+选项（含题型）判断是否为
        同一道题，而不是只看题号。相同身份在本次启动中只上传/请求一次。
        """
        body = f"{result.get('question_type', '')}\n{self._question_key(result)}"
        return "ocr:" + self._normalize_text(body)[:260]

    def _sample_anchor(self, result: Dict) -> str:
        return self._question_identity(result)

    @staticmethod
    def _is_sampling_question(result: Dict) -> bool:
        return result.get("question_type") in (
            "single_choice", "multiple_choice", "choice"
        )

    def _should_resample(self, results: List[Dict]) -> bool:
        for result in results:
            if not self._is_sampling_question(result):
                continue
            anchor = self._sample_anchor(result)
            if anchor not in self.answer_final:
                return True
        return False

    @staticmethod
    def _sample_temperature(index: int) -> float:
        temps = tuple(SAME_QUESTION_SAMPLE_TEMPERATURES or (0.0,))
        if not temps:
            return 0.0
        if index < len(temps):
            return float(temps[index])
        return float(temps[-1])

    def _sample_answer_key(self, sample: Dict) -> str:
        labels = self._answer_labels(sample)
        if labels:
            return ",".join(sorted(labels))
        return self._normalize_text(str(sample.get("answer", "")))

    def _aggregate_samples(self, samples: List[Dict], result: Dict) -> Dict:
        valid = [
            sample for sample in samples
            if sample.get("answer") not in ("?", "", None)
            and sample.get("source") != "error"
        ]
        if not valid:
            answer = dict(samples[-1]) if samples else {
                "answer": "?", "detail": "", "source": "error"
            }
            answer["sampling_finalized"] = True
            answer["sample_count"] = 0
            return answer
        keys = [self._sample_answer_key(sample) for sample in valid]
        counts = Counter(keys)
        max_count = max(counts.values())
        top = [key for key, count in counts.items() if count == max_count]
        first_key = keys[0]
        final_key = first_key if first_key in top else top[0]
        chosen = next(
            (sample for sample in valid
             if self._sample_answer_key(sample) == final_key),
            valid[-1]
        )
        final = dict(chosen)
        final["answer"] = final_key
        final["sample_count"] = len(valid)
        final["sample_votes"] = dict(counts)
        final["sampling_finalized"] = True

        final_labels = set(final_key.split(",")) if final_key else set()
        option_order = sorted((result.get("options") or {}).keys())
        label_counts = Counter()
        for key in keys:
            for label in set(part for part in key.split(",") if part):
                label_counts[label] += 1
        alternative_labels = [
            label for label in option_order
            if label_counts[label] > 0 and label not in final_labels
        ]
        final["alternative_labels"] = alternative_labels
        final["alternative_label_counts"] = {
            label: label_counts[label] for label in alternative_labels
        }
        final["sampling_summary"] = "，".join(
            f"{key}×{count}" for key, count in counts.items()
        )
        return final

    def _build_answer_item(
        self, answer: Dict, result: Dict, samples: List[Dict],
        max_samples: int, finalized: bool
    ) -> Dict:
        item = dict(answer)
        item["question"] = result.get("question", "")
        item["question_type"] = (
            answer.get("question_type") or result.get("question_type", "")
        )
        item["question_anchor"] = result.get("question_anchor", "")
        item["answer_display"] = self._answer_display(item, result)
        item["answer_has_content"] = self._answer_has_option_content(
            item, result
        )
        item["selected_option_lines"] = self._selected_option_lines(
            item, result
        )
        item["sampling_count"] = len(samples)
        item["sampling_max"] = max_samples
        item["sampling_finalized"] = bool(finalized)
        item["alternative_options"] = []
        if finalized:
            item["alternative_options"] = self._alternative_option_lines(
                answer.get("alternative_labels") or [],
                result,
                answer.get("alternative_label_counts") or {},
                answer.get("sample_count") or 0,
            )
        return item

    def _alternative_option_lines(
        self, labels: List[str], result: Dict,
        counts: Dict[str, int], sample_count: int
    ) -> List[str]:
        options = result.get("options") or {}
        if not labels or not options:
            return []
        auto_labeled = bool(result.get("options_auto_labeled"))
        lines = []
        for label in labels:
            if label not in options:
                continue
            if auto_labeled:
                line = option_lines_for_labels(label, options)[0]
            else:
                line = f"{label}. {options[label]}"
            if counts.get(label):
                line += f"（{counts[label]}/{sample_count or 4}次）"
            lines.append(line)
        return lines

    def _selected_option_lines(self, answer_item: Dict, result: Dict) -> List[str]:
        """无字母选项时，把选中的选项还原成“第三个选项：选项文字”。"""
        if result.get("question_type") not in (
            "single_choice", "multiple_choice", "choice"
        ):
            return []
        if not result.get("options_auto_labeled"):
            return []
        options = result.get("options") or {}
        labels = self._answer_labels(answer_item)
        return option_lines_for_labels(labels, options)

    def _maybe_resume_after_case(self, current_title: Optional[str] = None):
        """案例页标题/页面变化后，自动恢复之前开启的普通连续扫描。"""
        if not (self.paused and self.case_auto_resume and self.target_hwnd):
            return False
        if current_title is None:
            current_title = get_window_title(self.target_hwnd)
        if not current_title:
            return False
        if not self.case_resume_title:
            self.case_resume_title = current_title
            return False
        if current_title == self.case_resume_title:
            return False
        self.paused = False
        self.case_auto_resume = False
        self.case_resume_title = ""
        self.last_text = ""
        logger.info("已离开案例页，自动恢复普通连续扫描")
        self.status_signal.emit("已离开案例页，自动恢复连续扫描")
        return True

    def arm_case_auto_resume(self):
        """进入案例模式前调用：记住当前页面标题，离开该页面后自动恢复扫描。"""
        self.case_auto_resume = bool(self.target_hwnd)
        self.case_resume_title = (
            get_window_title(self.target_hwnd) if self.target_hwnd else ""
        )
        if self.case_auto_resume:
            logger.info(
                "案例模式将自动恢复扫描（当前页面标题：%s）",
                self.case_resume_title or "(空)",
            )

    def _uses_web_screenshot(self) -> bool:
        return getattr(self.ai, "provider_mode", "") in (
            MODE_CHATGPT_WEB_ONLY, MODE_CHATGPT_WEB_FIRST, MODE_DEEPSEEK
        )

    @staticmethod
    def _save_screenshot_for_ai(img) -> Optional[str]:
        """保存当前截图供 ChatGPT 网页上传；调用方负责在帧结束时删除。"""
        path = None
        try:
            fd, path = tempfile.mkstemp(
                prefix="autoanswer_screenshot_", suffix=".png"
            )
            os.close(fd)
            img.save(path, format="PNG")
            return path
        except Exception as e:  # pylint: disable=broad-except
            logger.warning("保存题目截图失败，将回退 OCR 文本：%s", e)
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
            return None

    def _process_screenshot_frame(self):
        """直接截图模式：原图上传 ChatGPT，不经过 OCR/去水印/题目去重。"""
        if not self.ai:
            return
        screenshot_path = None
        try:
            region = self._current_region()
            if region is None:
                return
            if not self._target_window_ready():
                return
            screenshot = self.sct.grab(region)
            from PIL import Image
            img = Image.frombytes(
                "RGB", screenshot.size, screenshot.bgra, "raw", "BGRX"
            )
            screenshot_path = self._save_screenshot_for_ai(img)
            if not screenshot_path:
                return

            t0 = time.time()
            self.status_signal.emit("正在提交截图给 GPT...")
            answer = self.ai.solve_screenshot(screenshot_path)
            t1 = time.time()

            if answer.get("source") in AI_ANSWER_SOURCES:
                self.api_count += 1

            if answer.get("fatal"):
                fatal_message = (
                    "ChatGPT 发送状态未确认，已暂停；"
                    "请检查对话后重启程序"
                )
                self._fatal_status_message = fatal_message
                logger.error(fatal_message)
                self.paused = True

            result = {
                "is_valid": True,
                "question": "（手动截图）",
                "options": {},
                "question_type": "screenshot",
                "raw_text": "",
                "question_anchor": "",
                "options_auto_labeled": False,
            }
            item = self._build_answer_item(
                answer, result, [], 1, False
            )
            self.result_signal.emit(item)

            logger.info(
                "✅ 截图直传完成: 【%s】 | 来源: %s | 耗时: %.2fs",
                self._answer_display(answer, result),
                answer.get("source", "unknown"),
                t1 - t0,
            )
            runtime = time.time() - self.start_time
            stats = (
                f"截图直传 | 运行: {int(runtime)}s | "
                f"AI调用: {self.api_count}次"
            )
            fatal_message = getattr(self, "_fatal_status_message", "")
            self.status_signal.emit(fatal_message or stats)
        except Exception as exc:  # pylint: disable=broad-except
            logger.error("截图直传处理失败: %s", exc)
        finally:
            if screenshot_path:
                try:
                    os.remove(screenshot_path)
                except OSError:
                    pass

    def _process_frame(self):
        """处理单帧：默认按单题模式识别；可在 config.py 切回多题模式。"""
        if not self.ocr or not self.ai:
            return

        screenshot_path = None
        try:
            t_total = time.time()

            t0 = time.time()
            region = self._current_region()
            if region is None:
                return
            if not self._target_window_ready():
                return
            screenshot = self.sct.grab(region)
            from PIL import Image
            img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
            t1 = time.time()

            if SINGLE_QUESTION_MODE:
                parsed = self.ocr.recognize(img)
                results = [parsed] if parsed.get('is_valid') else []
            else:
                results = self.ocr.recognize_questions(img)
            t2 = time.time()

            if not results:
                logger.info(f"⏱ 截图:{t1-t0:.2f}s OCR:{t2-t1:.2f}s → 未识别到有效题目，跳过")
                return

            raw_text = "\n".join(
                str(result.get("raw_text") or "") for result in results
            )
            if looks_like_case_page_text(raw_text):
                logger.info("检测到案例页，普通连续扫描跳过（请用 Ctrl+Alt+C）")
                return

            frame_text = "\n=====\n".join(
                self._question_key(result) for result in results
            )
            signature = self._normalize_text(frame_text)
            if self._is_similar_frame(signature) and not self._should_resample(results):
                return
            self.last_text = signature

            visual_match = None
            if IMAGE_DEDUPE_ENABLED and len(results) == 1:
                visual_match = self.image_deduper.match(img)

            if self._uses_web_screenshot():
                screenshot_path = self._save_screenshot_for_ai(img)
                if screenshot_path:
                    batch_total = len(results)
                    for batch_index, result in enumerate(results, 1):
                        result["screenshot_path"] = screenshot_path
                        result["screenshot_index"] = batch_index
                        result["screenshot_total"] = batch_total

            logger.info(
                "📝 识别到 %d 道题 | 截图:%.2fs OCR:%.2fs",
                len(results), t1 - t0, t2 - t1
            )

            answers = []
            total = len(results)
            max_samples = max(1, int(SAME_QUESTION_MAX_SAMPLES))
            chatgpt_mode = self._uses_web_screenshot()
            for index, result in enumerate(results, 1):
                logger.info(
                    "  第%d题 [%s] 锚点:%s: %s...",
                    index, result.get('question_type', '?'),
                    result.get('question_anchor') or '无',
                    result.get('question', '')[:60]
                )

                answer = None
                samples: List[Dict] = []
                anchor = ""
                item_sampling_final = False
                item_max_samples = max_samples
                if self._is_sampling_question(result):
                    anchor = self._sample_anchor(result)
                    samples = self.answer_samples.setdefault(anchor, [])
                    if any(
                        sample.get("source") in AI_ANSWER_SOURCES
                        for sample in samples
                    ):
                        item_max_samples = len(samples)
                    final = self.answer_final.get(anchor)
                    if final is not None:
                        answer = dict(final)
                        item_sampling_final = True
                        logger.info(
                            "↺ 第%d题使用已汇总答案（%d次采样）",
                            index, len(samples)
                        )
                    elif visual_match is not None:
                        answer = dict(visual_match.answer)
                        self.answer_final[anchor] = dict(answer)
                        item_sampling_final = True
                        logger.info(
                            "↺ 第%d题命中图像相似缓存（相似度 %.2f%%，"
                            "第%d张参考图；本次不上传）",
                            index, visual_match.score * 100.0,
                            visual_match.index + 1,
                        )
                    elif len(samples) >= item_max_samples:
                        answer = self._aggregate_samples(samples, result)
                        self.answer_final[anchor] = dict(answer)
                        item_sampling_final = True
                        logger.info(
                            "✅ 第%d题 采样汇总 %d/%d 答案: 【%s】 | 票数: %s",
                            index, len(samples), item_max_samples,
                            self._answer_display(answer, result),
                            answer.get("sampling_summary", "")
                        )
                    else:
                        # ChatGPT / DeepSeek 网页都按每题只请求一次执行。
                        # 第 1 次网页样本返回后就立即固定答案，避免重复上传截图。
                        while len(samples) < item_max_samples:
                            sample_number = len(samples) + 1
                            if chatgpt_mode and sample_number == 1:
                                self.status_signal.emit(
                                    f"正在请求网页 AI {index}/{total}..."
                                )
                            elif chatgpt_mode:
                                self.status_signal.emit(
                                    f"正在复核 {index}/{total}"
                                    f"（{sample_number}/{item_max_samples}）..."
                                )
                            else:
                                self.status_signal.emit(
                                    f"正在采样 {index}/{total}"
                                    f"（{sample_number}/{item_max_samples}）..."
                                )
                            t3 = time.time()
                            sample = self.ai.solve(
                                result,
                                temperature=self._sample_temperature(
                                    len(samples)
                                ),
                            )
                            t4 = time.time()

                            if sample.get('source') in AI_ANSWER_SOURCES:
                                self.api_count += 1
                            elif sample.get('source') == '本地库':
                                self.hit_count += 1

                            sample_valid = (
                                sample.get("answer") not in ("?", "", None)
                                and sample.get("source") != "error"
                            )
                            if not sample_valid:
                                logger.info(
                                    "采样 %d/%d 失败: %s",
                                    sample_number, item_max_samples,
                                    sample.get("source", "unknown")
                                )
                                if sample.get("fatal"):
                                    logger.error(
                                        "ChatGPT 发送状态未确认，已停止自动扫描；"
                                        "请检查 ChatGPT 对话后重启程序"
                                    )
                                    fatal_message = (
                                        "ChatGPT 发送状态未确认，已暂停扫描；"
                                        "请检查对话后重启程序"
                                    )
                                    self._fatal_status_message = fatal_message
                                    self.status_signal.emit(fatal_message)
                                    self.paused = True
                                answer = samples[0] if samples else sample
                                break
                            samples.append(dict(sample))
                            answer = sample
                            if sample.get("source") in AI_ANSWER_SOURCES:
                                # 网页 AI 每题只回答一次；一出现网页样本就固定。
                                item_max_samples = len(samples)
                            logger.info(
                                "✅ 第%d题 采样 %d/%d 答案: 【%s】 | 来源: %s | 耗时: %.2fs",
                                index, len(samples), item_max_samples,
                                self._answer_display(sample, result),
                                sample.get('source', 'unknown'), t4 - t3
                            )
                            if sample.get('detail'):
                                logger.debug(
                                    "   解析: %s",
                                    str(sample.get('detail'))[:50]
                                )
                            if (
                                sample_number == 1
                                and item_max_samples > 1
                                and total == 1
                            ):
                                interim = self._build_answer_item(
                                    sample, result, samples,
                                    item_max_samples, False
                                )
                                self.result_signal.emit(interim)
                            if len(samples) >= item_max_samples:
                                answer = self._aggregate_samples(
                                    samples, result
                                )
                                self.answer_final[anchor] = dict(answer)
                                item_sampling_final = True
                                logger.info(
                                    "✅ 第%d题 采样汇总 %d/%d 答案: 【%s】 | 票数: %s",
                                    index, len(samples), item_max_samples,
                                    self._answer_display(answer, result),
                                    answer.get("sampling_summary", "")
                                )
                                break
                        if not item_sampling_final and samples:
                            answer = dict(samples[0])
                        if answer is None:
                            answer = {
                                "answer": "?", "detail": "",
                                "source": "error"
                            }
                        item_sampling_final = bool(
                            answer.get("sampling_finalized")
                        )
                else:
                    key = self._question_identity(result)
                    cached = self.answer_cache.get(key)
                    if cached is not None:
                        answer = dict(cached)
                        logger.info("↺ 第%d题命中缓存", index)
                    elif visual_match is not None:
                        answer = dict(visual_match.answer)
                        self.answer_cache[key] = dict(answer)
                        logger.info(
                            "↺ 第%d题命中图像相似缓存（相似度 %.2f%%，"
                            "第%d张参考图；本次不上传）",
                            index, visual_match.score * 100.0,
                            visual_match.index + 1,
                        )
                    else:
                        self.status_signal.emit(f"正在解题 {index}/{total}...")
                        t3 = time.time()
                        answer = self.ai.solve(result)
                        t4 = time.time()

                        if answer.get('source') in AI_ANSWER_SOURCES:
                            self.api_count += 1
                        elif answer.get('source') == '本地库':
                            self.hit_count += 1

                        if (
                            answer.get('answer') not in ("?", "", None)
                            and answer.get('source') != 'error'
                        ):
                            self.answer_cache[key] = dict(answer)
                            if len(self.answer_cache) > 200:
                                self.answer_cache.pop(
                                    next(iter(self.answer_cache))
                                )
                        elif answer.get('fatal'):
                            logger.error(
                                "ChatGPT 发送状态未确认，已停止自动扫描；"
                                "请检查 ChatGPT 对话后重启程序"
                            )
                            fatal_message = (
                                "ChatGPT 发送状态未确认，已暂停扫描；"
                                "请检查对话后重启程序"
                            )
                            self._fatal_status_message = fatal_message
                            self.status_signal.emit(fatal_message)
                            self.paused = True

                        logger.info(
                            "✅ 第%d题 答案: 【%s】 | 来源: %s | 耗时: %.2fs",
                            index, self._answer_display(answer, result),
                            answer.get('source', 'unknown'), t4 - t3
                        )
                        if answer.get('detail'):
                            logger.debug(
                                "   解析: %s", str(answer.get('detail'))[:50]
                            )
                    item_sampling_final = False

                if (
                    IMAGE_DEDUPE_ENABLED
                    and len(results) == 1
                    and visual_match is None
                    and answer
                    and answer.get("answer") not in ("?", "", None)
                    and answer.get("source") != "error"
                ):
                    self.image_deduper.remember(img, answer)

                item = self._build_answer_item(
                    answer, result, samples, item_max_samples,
                    item_sampling_final
                )
                answers.append(item)

            elapsed_total = time.time() - t_total
            logger.info(
                "⏱ 总计:%.2fs | 截图:%.2fs | OCR:%.2fs | 题目数:%d",
                elapsed_total, t1 - t0, t2 - t1, total
            )

            if len(answers) == 1:
                self.result_signal.emit(answers[0])
            else:
                self.answers_signal.emit(answers)

            runtime = time.time() - self.start_time
            stats = f"运行: {int(runtime)}s | AI调用: {self.api_count}次 | 本地: {self.hit_count}次"
            fatal_message = getattr(self, "_fatal_status_message", "")
            if fatal_message:
                self.status_signal.emit(fatal_message)
            else:
                self.status_signal.emit(stats)

        except Exception as e:
            logger.error(f"处理帧失败: {e}")
        finally:
            if screenshot_path:
                try:
                    os.remove(screenshot_path)
                except OSError:
                    pass

    def _process_case_frame(self):
        """案例页：三栏 OCR -> 按轮次生成提问模板或最终判断。"""
        if not self.ocr or not self.ai:
            return

        try:
            t_total = time.time()
            region = self._current_region()
            if region is None:
                return
            t0 = time.time()
            if not self._target_window_ready():
                return
            screenshot = self.sct.grab(region)
            from PIL import Image
            img = Image.frombytes(
                "RGB", screenshot.size, screenshot.bgra, "raw", "BGRX"
            )
            t1 = time.time()

            case_data = self.ocr.recognize_case(img, CASE_PANEL_RATIOS)
            panels = case_data.get("panels") or {}
            if not case_data.get("is_valid") or not panels.get("question", "").strip():
                logger.info("案例页没有识别到题目内容，跳过")
                self.status_signal.emit("未识别到案例页内容")
                return
            t2 = time.time()

            panel_specs = (
                ("【左侧：题目/案例】", panels.get("question", "").strip()),
                ("【中间：AI协作区对话】", panels.get("chat", "").strip()),
                ("【右侧：当前初步观点】", panels.get("draft", "").strip()),
            )
            final_task = extract_case_task(panels.get("question", ""))
            current_round, total_rounds = parse_case_round(
                panels.get("chat", ""), panels.get("question", ""),
                panels.get("draft", ""),
            )
            new_attempt = (
                bool(
                    self.last_case_task and final_task
                    and final_task != self.last_case_task
                )
                or (
                    current_round == 1
                    and self.last_case_round not in (None, 1)
                )
                or (
                    current_round == 1
                    and self.last_case_round is None
                )
            )
            if new_attempt:
                clear_case_state()
                self.case_cache.clear()
            previous_state = previous_case_state(final_task, current_round)

            page_parts = []
            if final_task:
                page_parts.append(f"【最终要回答的问题】\n{final_task}")
            if previous_state:
                page_parts.append(
                    "【前几轮插件记忆（仅作参考，以当前页面为准）】\n"
                    + previous_state
                )
            page_parts.append("\n\n".join(
                f"{title}\n{text}" for title, text in panel_specs if text
            ))
            page_text = "\n\n".join(page_parts)
            logger.info(
                "📝 案例页 OCR: 题目%d字 / 对话%d字 / 草稿%d字 | 轮次:%s/%s | 最终任务:%s字 | 记忆:%s字 | OCR:%.2fs",
                len(panels.get("question", "")),
                len(panels.get("chat", "")),
                len(panels.get("draft", "")),
                current_round or "?",
                total_rounds or "?",
                len(final_task),
                len(previous_state),
                t2 - t1,
            )

            self.status_signal.emit("正在分析案例页...")
            case_result = {
                "question": page_text,
                "options": {},
                "question_type": "case_collab",
                "raw_text": page_text,
                "is_valid": True,
                "case_round": current_round,
                "case_total": total_rounds,
                "final_task": final_task,
                "case_state": previous_state,
            }
            left_signature = self._normalize_text(panels.get("question", ""))[:600]
            cache_key = (
                f"{final_task}\n{current_round}/{total_rounds}\n{left_signature}"
            )
            if current_round is None:
                # 轮次识别不到时只能靠对话内容区分，避免误复用不同轮
                cache_key += "\n" + self._normalize_text(
                    panels.get("chat", "")
                )[:500]
            cached_answer = self.case_cache.get(cache_key)
            from_cache = cached_answer is not None
            if from_cache:
                answer = dict(cached_answer)
                t3 = t4 = time.time()
                logger.info("同一轮已分析过，复用案例缓存，未调用网页 AI")
                self.status_signal.emit("本轮已有答案，未重复调用网页 AI")
            else:
                t3 = time.time()
                answer = self.ai.solve(case_result)
                t4 = time.time()
                if answer.get("source") in AI_ANSWER_SOURCES:
                    self.api_count += 1
                if (
                    answer.get("source") in AI_ANSWER_SOURCES
                    and answer.get("answer") not in ("?", "", None)
                ):
                    self.case_cache[cache_key] = dict(answer)
                    if len(self.case_cache) > 20:
                        self.case_cache.pop(next(iter(self.case_cache)))
            new_state = str(answer.get("case_state") or "").strip()
            if (
                new_state and final_task
                and answer.get("case_stage") != "final"
            ):
                save_case_state(
                    final_task, current_round, total_rounds, new_state
                )
                logger.info("   已保存本轮状态记忆 (%d字)", len(new_state))

            stage_label = (
                "最终判断" if answer.get("case_stage") == "final"
                else "本轮提问模板"
            )
            logger.info(
                "✅ 案例页 [%s]: %s",
                stage_label, str(answer.get("answer", ""))[:120],
            )
            logger.info(
                "   分析/缺口: %s",
                str(answer.get("detail", ""))[:120],
            )

            item = dict(answer)
            item["question"] = "案例分析页"
            item["question_type"] = "case_collab"
            item["case_round"] = current_round
            item["case_total"] = total_rounds
            item["final_task"] = final_task
            item["case_cached"] = from_cache
            self.last_case_round = current_round
            self.last_case_task = final_task
            self.result_signal.emit(item)

            runtime = time.time() - self.start_time
            stats = (
                f"运行: {int(runtime)}s | AI调用: {self.api_count}次 | "
                f"本地: {self.hit_count}次"
            )
            if from_cache:
                stats += " | 本轮已缓存（未重复调用网页 AI）"
            if self.paused and self.case_auto_resume:
                stats += " | 案例模式：离开此页后自动恢复普通扫描"
            self.status_signal.emit(stats)
            logger.info(
                "⏱ 案例页总计:%.2fs | 截图:%.2fs | OCR:%.2fs | 网页AI:%.2fs",
                time.time() - t_total, t1 - t0, t2 - t1, t4 - t3,
            )

        except Exception as e:
            logger.error(f"处理案例页失败: {e}")
            self.status_signal.emit("案例页处理失败")

    def update_region(self, new_region: Dict):
        """更新捕获区域"""
        self.region = new_region
        self.last_text = ""
        self._foreground_skip_logged = False
        logger.info(f"捕获区域已更新: {new_region}")

    def set_window_target(self, hwnd: int):
        """切换到窗口模式，识别范围跟随指定窗口。"""
        self.target_hwnd = int(hwnd or 0)
        self.target_title = get_window_title(self.target_hwnd)
        self.last_text = ""
        self._missing_window_logged = False
        self._foreground_skip_logged = False
        logger.info("已绑定识别窗口: %s (hwnd=%s)", self.target_title, self.target_hwnd)

    def clear_window_target(self):
        """取消窗口模式，恢复为固定区域模式。"""
        if self.target_hwnd:
            logger.info("已取消窗口绑定，恢复区域模式")
        self.target_hwnd = 0
        self.target_title = ""
        self.last_text = ""
        self._missing_window_logged = False
        self._foreground_skip_logged = False

    def pause(self) -> bool:
        """切换暂停状态（手动暂停会取消案例离开后的自动恢复）。"""
        self.case_auto_resume = False
        self.case_resume_title = ""
        self.paused = not self.paused
        return self.paused

    def stop(self):
        """停止线程"""
        self.running = False
        logger.info("正在停止捕获线程...")

    def trigger_capture(self):
        """触发一次识别"""
        self.single_shot = True

    def trigger_case(self):
        """触发一次案例分析"""
        self.case_shot = True


class AutoAnswerApp:
    """主应用类"""
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setApplicationName("DeepSeek答题助手")

        # 创建悬浮窗
        self.overlay = AnswerOverlay()

        # 创建捕获线程
        self.thread = CaptureThread()
        self.thread.result_signal.connect(self.overlay.show_answer)
        self.thread.answers_signal.connect(self.overlay.show_answers)
        self.thread.status_signal.connect(self.overlay.update_status)

        # 初始化热键处理器（线程安全）
        self.hotkey_handler = HotkeyHandler()
        self.hotkey_handler.select_region_signal.connect(self._on_select_region)
        self.hotkey_handler.select_window_signal.connect(self._on_select_window)
        self.hotkey_handler.toggle_pause_signal.connect(self._on_toggle_pause)
        self.hotkey_handler.capture_signal.connect(self._on_capture)
        self.hotkey_handler.case_signal.connect(self._on_case)
        self.hotkey_handler.exit_signal.connect(self._on_exit)
        self.hotkey_handler.setup_hotkeys()

        # 启动线程
        self.thread.start()
        if DIRECT_SCREENSHOT_MODE:
            status_prefix = (
                f"状态：直接截图模式（{mouse_capture_label()} 提交一次截图）"
            )
        elif AUTO_START_SCANNING:
            status_prefix = "状态：连续扫描中 ▶"
        elif MOUSE_CAPTURE_ENABLED:
            status_prefix = (
                f"状态：手动模式（{mouse_capture_label()} 识别一次；"
                f"{pretty_hotkey(HOTKEY_PAUSE)} 切换连续扫描）"
            )
        else:
            status_prefix = (
                f"状态：已暂停（先 {pretty_hotkey(HOTKEY_SELECT_WINDOW)} 绑定题目窗口，"
                f"再 {pretty_hotkey(HOTKEY_PAUSE)} 开始）"
            )
        if DIRECT_SCREENSHOT_MODE:
            status_suffix = (
                f"{mouse_capture_label()} 提交 / "
                f"{pretty_hotkey(HOTKEY_SELECT_WINDOW)} 绑定窗口 / "
                f"{pretty_hotkey(HOTKEY_EXIT)} 退出"
            )
        else:
            status_suffix = (
                f"{pretty_hotkey(HOTKEY_PAUSE)} 暂停/开始 / "
                f"{pretty_hotkey(HOTKEY_CASE)} 案例 / "
                f"{pretty_hotkey(HOTKEY_SELECT_WINDOW)} 绑定窗口"
            )
        self.overlay.update_status(f"{status_prefix} | {status_suffix}")
        logger.info("应用启动完成")

    def _on_capture(self):
        """手动触发一次识别（主线程）"""
        if DIRECT_SCREENSHOT_MODE:
            logger.info("⚡ 手动触发截图提交给 GPT...")
            self.overlay.show_message("正在提交截图给 GPT...")
        else:
            logger.info("⚡ 手动触发识别...")
            self.overlay.show_message("正在识别...")
        self.thread.trigger_capture()

    def _on_case(self):
        """手动触发案例分析（主线程）"""
        if DIRECT_SCREENSHOT_MODE:
            message = "直接截图模式不支持案例页，请按鼠标侧键提交普通题目"
            logger.info(message)
            self.overlay.show_message(message)
            return
        logger.info("⚡ 手动触发案例分析...")
        if not self.thread.paused:
            self.thread.paused = True
            self.thread.arm_case_auto_resume()
            logger.info("案例模式：已暂停普通连续扫描，离开案例页后自动恢复")
        elif self.thread.case_auto_resume:
            # 连续分析同一案例页的下一轮，刷新页面标题
            self.thread.arm_case_auto_resume()
        self.overlay.show_message("正在分析案例页...")
        self.thread.trigger_case()

    def _on_select_region(self):
        """重新框选区域（在主线程执行）"""
        logger.info("触发区域选择...")
        was_paused = self.thread.paused
        self.thread.paused = True

        print("\n" + "=" * 40)
        print("请框选要捕获的屏幕区域...")
        print("=" * 40)

        try:
            import subprocess
            result = subprocess.run(
                [sys.executable, REGION_SELECTOR_SCRIPT],
                timeout=60
            )
            try:
                with open(REGION_JSON, "r", encoding="utf-8") as f:
                    new_region = json.load(f)
                    self.thread.update_region(new_region)
                    self.thread.clear_window_target()
                    try:
                        os.remove(WINDOW_TARGET_JSON)
                    except OSError:
                        pass
                    self.overlay.show_message("区域已更新 ✓")
            except Exception as e:
                logger.error(f"加载新区域失败: {e}")
                self.overlay.show_message("区域加载失败 ✗")
        except subprocess.TimeoutExpired:
            logger.warning("区域选择超时")
            self.overlay.show_message("选择超时 ✗")
        except Exception as e:
            logger.error(f"区域选择失败: {e}")
            self.overlay.show_message("选择失败 ✗")
        finally:
            if not was_paused:
                self.thread.paused = False

    def _on_select_window(self):
        """把当前前台窗口设为识别目标（主线程执行）。"""
        hwnd = get_foreground_window()
        if not is_bindable_window(hwnd):
            message = (
                "绑定失败：请先把目标窗口点到最前面，再按 "
                + pretty_hotkey(HOTKEY_SELECT_WINDOW)
            )
            logger.warning(message)
            self.overlay.show_message(message)
            return

        title = get_window_title(hwnd)
        try:
            save_target_file(WINDOW_TARGET_JSON, hwnd)
            self.thread.set_window_target(hwnd)
        except OSError as exc:
            logger.error("保存窗口绑定失败: %s", exc)
            self.overlay.show_message("窗口绑定保存失败 ✗")
            return

        if DIRECT_SCREENSHOT_MODE:
            self.overlay.show_message(
                f"已绑定窗口：{title[:24]}（{mouse_capture_label()} 提交一次截图）"
            )
        elif MOUSE_CAPTURE_ENABLED and not AUTO_START_SCANNING:
            self.overlay.show_message(
                f"已绑定窗口：{title[:24]}（{mouse_capture_label()} 识别一次，"
                f"{pretty_hotkey(HOTKEY_PAUSE)} 连续扫描）"
            )
        else:
            self.overlay.show_message(
                f"已绑定窗口：{title[:24]}（按 {pretty_hotkey(HOTKEY_PAUSE)} 开始）"
            )
        logger.info("已绑定窗口: %s (hwnd=%s)", title, hwnd)

    def _on_toggle_pause(self):
        """切换暂停状态（主线程）"""
        if DIRECT_SCREENSHOT_MODE:
            message = "直接截图模式仅手动：按鼠标侧键提交一次；连续扫描已关闭"
            logger.info(message)
            self.overlay.show_message(message)
            return
        is_paused = self.thread.pause()
        if is_paused:
            mouse_hint = (
                f"{mouse_capture_label()} 普通识别 / "
                if MOUSE_CAPTURE_ENABLED else
                f"{pretty_hotkey(HOTKEY_CAPTURE)} 普通识别 / "
            )
            status = (
                f"已暂停 ⏸ | {mouse_hint}"
                f"{pretty_hotkey(HOTKEY_CASE)} 案例分析"
            )
        else:
            status = (
                f"连续扫描中 ▶ | 按 {pretty_hotkey(HOTKEY_PAUSE)} 暂停"
            )
        self.overlay.show_message(status)
        logger.info(status)

    def _on_exit(self):
        """退出程序（主线程）"""
        print("\n" + "=" * 40)
        print("正在退出...")
        print("=" * 40)

        runtime = time.time() - self.thread.start_time
        logger.info(f"运行时长: {int(runtime)}秒")
        logger.info(f"AI调用次数: {self.thread.api_count}")
        logger.info(f"本地库命中: {self.thread.hit_count}")

        self.hotkey_handler.stop()
        self.thread.stop()
        self.thread.wait(3000)
        self.app.quit()

    def run(self):
        """运行应用"""
        logger.info("进入主事件循环...")
        sys.exit(self.app.exec_())


def main():
    print("\n" + "=" * 50)
    print("  AutoAnswer 自动答题助手 v2.0")
    print("  基于 RapidOCR + ChatGPT网页 / DeepSeek网页")
    print(f"  AI模式: {provider_mode_label(AI_PROVIDER_MODE)}")
    print("=" * 50 + "\n")

    # 检查依赖
    check_dependencies()

    try:
        app = AutoAnswerApp()
        app.run()
    except KeyboardInterrupt:
        logger.info("收到键盘中断，正在退出...")
        sys.exit(0)
    except Exception as e:
        logger.error(f"应用异常退出: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
