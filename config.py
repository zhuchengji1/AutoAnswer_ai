# ================== 本地环境配置 ==================
# 从同目录 .env 读取 KEY=VALUE，也可以用环境变量。
# 当前版本不使用 DeepSeek API，也不需要 DEEPSEEK_API_KEY。
# AI 服务通过调试 Edge 中已登录的 ChatGPT / DeepSeek 网页访问。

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

# ================== AI 主选 / 备选模式 ==================
# chatgpt_web_only    = 只用外部浏览器里的 ChatGPT 网页（默认；不启动 DeepSeek 窗口）
# chatgpt_web_first   = ChatGPT 网页主选；失败/超时后改用 DeepSeek 网页备选
# deepseek            = 只用外部浏览器里的 DeepSeek 网页（不再调用 DeepSeek API）
# 别名 chatgpt/gpt_web/chatgpt_web 等价于只选 ChatGPT；gpt_web_first 等价于带备选。
AI_PROVIDER_MODE = os.environ.get(
    "AI_PROVIDER_MODE", "chatgpt_web_only"
).strip().lower()

# ================== 外部 ChatGPT 网页配置 ==================
# 由 start_chatgpt_browser.bat 启动的独立 Microsoft Edge；需保持运行并登录 ChatGPT。
CHATGPT_WEB_CDP_URL = os.environ.get(
    "CHATGPT_WEB_CDP_URL", "http://127.0.0.1:9222"
).rstrip("/")

# ChatGPT 首页地址（一般不需要修改）
CHATGPT_WEB_CHAT_URL = os.environ.get(
    "CHATGPT_WEB_CHAT_URL", "https://chatgpt.com/"
)

# 单次等待 ChatGPT 网页回复的最长秒数；复杂问题可能需要更久
CHATGPT_WEB_TIMEOUT = float(os.environ.get("CHATGPT_WEB_TIMEOUT", "120"))

# 主选网页失败后多少秒内跳过它，直接用备选，避免每次重复等待。
CHATGPT_WEB_RETRY_COOLDOWN = float(
    os.environ.get("CHATGPT_WEB_RETRY_COOLDOWN", "60")
)

# 连接调试端口的短超时（秒）
CHATGPT_WEB_CDP_TIMEOUT = float(
    os.environ.get("CHATGPT_WEB_CDP_TIMEOUT", "3")
)

# 每次启动程序后首次使用 GPT 时，是否新建一个 ChatGPT 对话。
# true：首次使用自动打开 /new 新建一个对话，本次运行所有题目复用该对话；
# false：不新建，继续使用 Edge 里当前打开的对话，但本次运行仍固定使用它。
CHATGPT_WEB_NEW_CHAT = os.environ.get(
    "CHATGPT_WEB_NEW_CHAT", "true"
).strip().lower() in ("1", "true", "yes", "on")

# 本次任务要复用的 ChatGPT 对话 URL。留空时按 CHATGPT_WEB_NEW_CHAT 的原有规则。
# 指定后，首次使用 ChatGPT 会打开该对话（不新建），本次运行所有题目都固定用它；
# 如果无法打开/激活这个对话，则新建一个对话，并以当前具体时间重命名它，
# 本次运行的所有题目仍使用这个新对话。
CHATGPT_WEB_CONVERSATION_URL = os.environ.get(
    "CHATGPT_WEB_CONVERSATION_URL", ""
).strip()

# 启动程序时，如果本机调试端口没有打开，是否自动启动独立的 Microsoft Edge。
# 首次使用时仍需在该 Edge 窗口中登录 ChatGPT / DeepSeek 网页；
# 登录状态会保存在独立用户目录中。
CHATGPT_WEB_AUTO_LAUNCH_EDGE = os.environ.get(
    "CHATGPT_WEB_AUTO_LAUNCH_EDGE", "true"
).strip().lower() in ("1", "true", "yes", "on")

# ================== 外部 DeepSeek 网页配置 ==================
# 与 ChatGPT 共用同一个独立 Edge 调试浏览器和调试端口。
DEEPSEEK_WEB_CHAT_URL = os.environ.get(
    "DEEPSEEK_WEB_CHAT_URL", "https://chat.deepseek.com/"
)

# 单次等待 DeepSeek 网页回复的最长秒数
DEEPSEEK_WEB_TIMEOUT = float(
    os.environ.get("DEEPSEEK_WEB_TIMEOUT", "120")
)

# 每次启动程序后首次使用 DeepSeek 时，是否新建一个 DeepSeek 对话。
# true：首次使用自动点“开启新对话”，本次运行所有题目复用该对话；
# false：不新建，继续使用当前 DeepSeek 对话，并在本次运行中固定使用它。
DEEPSEEK_WEB_NEW_CHAT = os.environ.get(
    "DEEPSEEK_WEB_NEW_CHAT", "true"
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

# 鼠标手动触发：默认用鼠标侧键 X1/X2 触发一次普通识别（等价 Ctrl+F3）。
# 所有按键走全局低层鼠标钩子并被拦截，浏览器不会收到侧键后退/前进；
# 程序退出后恢复。支持 "x1" / "x2" / "middle"，可填多个。
MOUSE_CAPTURE_ENABLED = True
MOUSE_CAPTURE_BUTTONS = ("x1", "x2")

# 扫描间隔（秒）
SCAN_INTERVAL = 1.0

# 当前两个网页模式均按每题只请求一次、只上传一次截图执行，因此默认 1。
# 这里保留原来的多次采样配置与聚合代码，仅作为以后显式开启时的扩展点。
SAME_QUESTION_MAX_SAMPLES = 1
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

# 直接截图模式：按鼠标侧键时只截图，不运行 OCR、不去水印、不做题号/同题去重，
# 直接把原始截图提交给 ChatGPT 网页，并把回复显示在悬浮窗。
# True = 当前的手动截图直传模式；False = 旧的 OCR/去重/自动扫描模式。
DIRECT_SCREENSHOT_MODE = True

# 页面文字基本没变时跳过重复识别：前后文字相似度达到该值就不再重新作答（0~1，越大越严格）
DEDUPE_SIMILARITY = 0.90

# 题目截图像素去重（按当前用户要求改为 99%）。
# 比较当前目标窗口截图与本次运行中已处理题目的截图：
# 相同像素比例达到 IMAGE_DEDUPE_SIMILARITY 时，认为同题并复用上次答案。
# 注意：整张截图包含浏览器栏、水印和固定模板，不同题目的像素相似度也可能很高；
# 实测 20 道不同题目在 95% 阈值下会被合并成 2 组；99% 阈值下这 20 题未见误合并。
# 像素容差 10：每个通道差值 <=10 就认为该像素相同，避免时钟、倒计时、抗锯齿和
# 截图压缩造成的微小差异让同一题匹配失败。设为 0 则要求每个通道完全相同。
IMAGE_DEDUPE_ENABLED = True
IMAGE_DEDUPE_SIMILARITY = 0.99
IMAGE_DEDUPE_PIXEL_TOLERANCE = 10
IMAGE_DEDUPE_MAX_IMAGES = 30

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
# 识别文本中包含任意一个关键词即命中，可直接返回答案，不调用网页 AI。
LOCAL_KNOWLEDGE = {}
