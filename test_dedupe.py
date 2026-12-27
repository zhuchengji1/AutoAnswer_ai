"""测试页面文字相似度去重。"""
from main import CaptureThread


def main() -> int:
    worker = CaptureThread()
    worker.last_text = ""

    original = worker._normalize_text(
        "请简述风能作为可再生能源的两个优点。"
    )
    worker.last_text = original

    same = worker._normalize_text(
        "请简述风能作为可再生能源的两个优点"
    )
    ocr_typo = worker._normalize_text(
        "请简述风能作为可再生能源的两入优点。"
    )
    different = worker._normalize_text(
        "中国的首都是哪座城市？"
    )

    print("same:", worker._is_similar_frame(same))
    print("ocr_typo:", worker._is_similar_frame(ocr_typo))
    print("different:", worker._is_similar_frame(different))

    if not worker._is_similar_frame(same):
        print("FAIL: same text not recognized")
        return 1
    if not worker._is_similar_frame(ocr_typo):
        print("FAIL: OCR typo not tolerated")
        return 1
    if worker._is_similar_frame(different):
        print("FAIL: different question wrongly treated as same")
        return 1
    print("PASS: fuzzy dedupe works")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
