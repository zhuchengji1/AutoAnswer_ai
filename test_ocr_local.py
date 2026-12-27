"""本地测试：生成一张练习题目图片，并走 OCREngine 的识别/解析流程。"""
import json
import sys

from PIL import Image, ImageDraw, ImageFont

from ocr_engine import OCREngine


def make_image(path: str) -> None:
    width, height = 1000, 420
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 32)
    lines = [
        "1. 下列哪一项属于可再生能源？",
        "A. 煤炭",
        "B. 风能",
        "C. 石油",
        "D. 天然气",
    ]
    y = 40
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += 68
    image.save(path)
    print("saved:", path)


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "practice_question.png"
    make_image(path)

    print("loading RapicOCR...")
    engine = OCREngine(use_gpu=False, lang="ch", show_log=False)
    result = engine.recognize(Image.open(path))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("is_valid:", result.get("is_valid"), "confidence:", result.get("confidence"))


if __name__ == "__main__":
    main()
