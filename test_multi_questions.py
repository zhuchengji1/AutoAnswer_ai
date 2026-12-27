"""测试一屏多题：OCR 拆分 + 真实 DeepSeek 分别作答。"""
import json
import sys

from PIL import Image, ImageDraw, ImageFont

import config
from ai_solver import DeepSeekSolver
from ocr_engine import OCREngine


LINES = [
    "1. 下列哪一项属于可再生能源？",
    "A. 煤炭",
    "B. 风能",
    "C. 石油",
    "D. 天然气",
    "",
    "2. 中国的首都是哪座城市？",
    "A. 上海",
    "B. 北京",
    "C. 广州",
    "D. 深圳",
    "",
    "3. 请简述风能作为可再生能源的两个优点。",
]


def make_multi_image(path: str) -> None:
    width = 1100
    line_height = 48
    image = Image.new("RGB", (width, 30 + line_height * len(LINES) + 30), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 28)
    y = 30
    for line in LINES:
        if line:
            draw.text((30, y), line, fill="black", font=font)
        y += line_height
    image.save(path)
    print("saved:", path)


def main() -> int:
    image_path = "practice_multi.png"
    make_multi_image(image_path)

    engine = OCREngine(use_gpu=False, lang="ch", show_log=False)
    questions = engine.recognize_questions(Image.open(image_path))
    print("recognized questions:", len(questions))
    for index, question in enumerate(questions, 1):
        print(f"--- 第{index}题 ---")
        print("question:", repr(question.get("question")))
        print("options:", question.get("options"))
        print("type:", question.get("question_type"), "valid:", question.get("is_valid"))

    if len(questions) != 3:
        print("拆分失败，期望 3 道题")
        return 1

    if not config.DEEPSEEK_API_KEY:
        print("未配置 DEEPSEEK_API_KEY")
        return 1
    solver = DeepSeekSolver(
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL,
        model=config.DEEPSEEK_MODEL,
        enable_search=config.DEEPSEEK_ENABLE_SEARCH,
    )
    for index, question in enumerate(questions, 1):
        result = solver.solve(question)
        print(f"第{index}题结果:", json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
