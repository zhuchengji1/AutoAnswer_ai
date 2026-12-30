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

    q11 = {
        "question": (
            "COSMX冠宇\n"
            "当前时间：2026-12-3015:43:43（北京时间）\n"
            "您好测试用户\n第11题\n72s\n数据雕塑是一种新兴的艺术形式。"
        ),
        "options": {"A": "数据雕塑展览后，部分观众开始讨论数据隐私。"},
    }
    q11_next = {
        "question": (
            "COSMX冠宇\n"
            "当前时间：2026-12-3015:43:59（北京时间）\n"
            "您好测试用户\n第11题\n56s\n数据雕塑是一种新兴的艺术形式。"
        ),
        "options": {"A": "数据雕塑展览后，部分观众开始讨论数据隐私。"},
    }
    key_a = CaptureThread._question_key(q11)
    key_b = CaptureThread._question_key(q11_next)
    print("clock/timer removed:", key_a == key_b)
    if key_a != key_b:
        print("FAIL: changing clock/timer changes question identity")
        return 1
    if "当前时间" in key_a or "72s" in key_a:
        print("FAIL: volatile UI text remained in question identity")
        return 1
    print("PASS: fuzzy dedupe works")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
