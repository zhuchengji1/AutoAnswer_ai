# ================== DeepSeek API配置 ==================
# 密钥优先从环境变量或本目录下的 .env 文件读取，避免把 Key 写进代码。
# .env 文件内容示例（只写一行）：
#   DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
# 也可以设置 DEEPSEEK_BASE_URL / DEEPSEEK_MODEL / DEEPSEEK_ENABLE_SEARCH。

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_local_env() -> None:
    """读取同目录 .env（KEY=VALUE），不覆盖已存在的环境变量。"""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    # utf-8-sig 兼容记事本等工具写入的 UTF-8 BOM
    for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_local_env()

# 从 https://platform.deepseek.com/ 获取API密钥
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")

# DeepSeek API地址
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")

# 模型选择：deepseek-chat(便宜+联网) / deepseek-reasoner(推理强)
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# 是否启用联网搜索（仅当你的模型服务商支持 enable_search 时才开启）
DEEPSEEK_ENABLE_SEARCH = os.environ.get(
    "DEEPSEEK_ENABLE_SEARCH", "false"
).strip().lower() in ("1", "true", "yes", "on")

# ================== 屏幕捕获配置 ==================

# 默认捕获区域（后面用工具重新框选）
CAPTURE_REGION = {
    "left": 100,
    "top": 100,
    "width": 800,
    "height": 600
}

# 快捷键
HOTKEY_SELECT = "ctrl+f1"           # 框选屏幕区域
HOTKEY_PAUSE = "ctrl+f2"            # 暂停/继续
HOTKEY_CAPTURE = "ctrl+f3"          # 手动触发一次识别
HOTKEY_CASE = "ctrl+alt+c"          # 案例分析页：按轮次给提问模板/最终判断
HOTKEY_SELECT_WINDOW = "ctrl+alt+b"    # 绑定当前前台窗口（不用 Ctrl+F4，避免误关浏览器标签页）
HOTKEY_EXIT = "ctrl+q"              # 退出

# 扫描间隔（秒）
SCAN_INTERVAL = 1.0

# 同一道题的多次采样。题目序号不变时，最多向 API 提交这么多次，
# 第 4 次后用多数票汇总；设为 1 可关闭采样。
SAME_QUESTION_MAX_SAMPLES = 4
# 每次采样的 temperature；全部保持 0，尽量减少模型随机性、让重复采样更稳定。
# 如果希望产生不同答案用于比较，可自行调高后面的值（例如 0.0, 0.2, 0.4, 0.6）。
SAME_QUESTION_SAMPLE_TEMPERATURES = (0.0, 0.0, 0.0, 0.0)

# 启动后是否自动开始连续扫描。
# 默认 False：启动后先暂停，避免在浏览器首页或加载中误识别。
# 建议流程：打开题目页 → Ctrl+Alt+B 绑定该浏览器窗口 → Ctrl+F2 开始连续扫描。
AUTO_START_SCANNING = False

# 绑定浏览器窗口后，只有该窗口位于前台时才自动截图识别；
# 避免用户切到终端/聊天窗口时，把别的窗口文字当成题目或案例内容。
# 若希望目标窗口不在前台时也继续截图，可设为 False。
SCAN_ONLY_WHEN_TARGET_FOREGROUND = True

# 当前使用场景：每次只识别一道题（不自动拆分同一画面里的多道题）
# 如果以后需要一屏多题模式，可改为 False
SINGLE_QUESTION_MODE = True

# 页面文字基本没变时跳过重复识别：前后文字相似度达到该值就不再重新作答（0~1，越大越严格）
DEDUPE_SIMILARITY = 0.90

# 案例页三栏的宽度比例（左：题目，中：AI协作区，右：初步观点）
# 按浏览器页面内容区域宽度划分；如果页面版式改变可微调。
CASE_PANEL_RATIOS = (0.29, 0.70)

# 最后一轮是否让模型二次复核/重写最终备忘录，专门检查是否只复述数据、缺少策略要素
CASE_FINAL_REVIEW = True

# 浅灰字体水印处理：
# off    = 不处理
# auto   = 浅色页面且检测到较多灰色文字像素时，OCR 前把浅灰像素擦成白色
# always = 始终按阈值擦除浅灰像素
OCR_WATERMARK_MODE = "auto"
# 清理方式：otsu = 自动估算阈值（推荐，能处理深浅不一的灰色水印）；
# threshold = 固定使用下面的 OCR_WATERMARK_GRAY 阈值。
OCR_WATERMARK_METHOD = "otsu"
# 固定阈值模式时：亮度 >= 该值的低饱和像素会被擦白（0-255）。
# 水印仍有残留可调低（如 190/180）；题干或选项变淡/缺失则调高（如 220/230）。
OCR_WATERMARK_GRAY = 210
# 只处理低饱和度的灰色，保留彩色文字；范围 0-255。
OCR_WATERMARK_SATURATION = 45

# 悬浮窗初始位置（之后可以用鼠标直接拖动，程序会记住位置）
# 可选："bottom-right" / "top-right" / "bottom-left" / "top-left" / "center"
# 也可以写具体坐标，例如：OVERLAY_POSITION = {"x": 200, "y": 300}
OVERLAY_POSITION = "bottom-right"

# 让悬浮窗不出现在截屏结果里，避免 OCR 读到自己的答案。
# 需要 Windows 10 2004 及以上；如果确实需要把悬浮窗也截进去，改成 False。
EXCLUDE_OVERLAY_FROM_CAPTURE = True

# Local Knowledge 本地知识库
# 格式：{"条目名": {"keys": ["关键词1", "关键词2"], "answer": "A", "detail": "解析"}}
# 识别文本中包含任意一个关键词即命中，可直接返回答案，不调用 API。
LOCAL_KNOWLEDGE = {}
