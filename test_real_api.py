"""用 .env 中配置的真实 DeepSeek API 跑一次 OCR -> 解题。"""
import json
import sys

from PIL import Image

import config
from ai_solver import DeepSeekSolver
from ocr_engine import OCREngine
from test_ocr_local import make_image


def main() -> int:
    if not config.DEEPSEEK_API_KEY or config.DEEPSEEK_API_KEY.startswith("sk-your-"):
        print("未配置 DEEPSEEK_API_KEY，请检查 .env")
        return 1

    image_path = "practice_question.png"
    make_image(image_path)

    engine = OCREngine(use_gpu=False, lang="ch", show_log=False)
    ocr_result = engine.recognize(Image.open(image_path))
    print("question:", ocr_result.get("question"))
    print("options:", ocr_result.get("options"))
    print("is_valid:", ocr_result.get("is_valid"))
    if not ocr_result.get("is_valid"):
        print("OCR 未识别出有效题目")
        return 1

    solver = DeepSeekSolver(
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL,
        model=config.DEEPSEEK_MODEL,
        enable_search=config.DEEPSEEK_ENABLE_SEARCH,
    )
    result = solver.solve(ocr_result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("answer") not in ("?", "") else 1


if __name__ == "__main__":
    sys.exit(main())
