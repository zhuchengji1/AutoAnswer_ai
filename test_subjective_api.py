"""测试主观题：OCR（无选项、带题号）-> 真实 DeepSeek 调用。"""
import json
import sys

from PIL import Image, ImageDraw, ImageFont

import config
from ai_solver import DeepSeekSolver
from ocr_engine import OCREngine


def make_subjective_image(path: str) -> None:
    image = Image.new("RGB", (1000, 180), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 28)
    draw.text(
        (30, 50),
        "1. 请简述风能作为可再生能源的两个优点。",
        fill="black",
        font=font,
    )
    image.save(path)
    print("saved:", path)


def main() -> int:
    image_path = "practice_subjective.png"
    make_subjective_image(image_path)

    engine = OCREngine(use_gpu=False, lang="ch", show_log=False)
    ocr_result = engine.recognize(Image.open(image_path))
    print("question:", repr(ocr_result.get("question")))
    print("options:", ocr_result.get("options"))
    print("question_type:", ocr_result.get("question_type"))
    print("is_valid:", ocr_result.get("is_valid"))
    if not ocr_result.get("is_valid") or ocr_result.get("question_type") != "open_ended":
        print("主观题 OCR 判定失败")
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
    result = solver.solve(ocr_result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("answer length:", len(result.get("answer", "")))
    return 0 if result.get("answer") not in ("", "?", None) else 1


if __name__ == "__main__":
    sys.exit(main())
