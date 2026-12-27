"""题型识别与无标签选项拆分测试（不调用网页 AI、不加载 OCR 模型）。"""
from ocr_engine import OCREngine


def make_engine() -> OCREngine:
    return object.__new__(OCREngine)


def check(name: str, actual, expected) -> bool:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} {name}: {actual!r} (expected {expected!r})")
    return ok


def main() -> int:
    engine = make_engine()
    ok = True

    # 示例题：四个没有 A/B/C/D 标签的选项，选项里有“是否”，题目是单选
    sample_stem = (
        "AI建议你简化一个内部流程，比如减少审批节点或压缩信息同步环节，"
        "以提升效率。你会先关注什么？"
    )
    sample_options = {
        "A": "这个建议能否减少步骤，让流程看起来更轻、更快。",
        "B": "这个建议是否容易向领导和相关部门解释清楚",
        "C": "这个建议是否适合快速试点，先小范围验证效果。",
        "D": "这个建议会影响哪些相关方、数据流、审批责任和后续卖流程",
    }
    ok &= check(
        "sample type",
        engine._detect_question_type(sample_stem, sample_options),
        "single_choice",
    )

    # 无标签选项按版面拆成 A/B/C/D
    records = [
        {
            "text": "24." + sample_stem,
            "top": 183, "bottom": 270, "left": 12, "height": 87, "score": 0.95,
        },
        {
            "text": sample_options["A"],
            "top": 366, "bottom": 414, "left": 181, "height": 48, "score": 0.92,
        },
        {
            "text": sample_options["B"],
            "top": 548, "bottom": 593, "left": 181, "height": 45, "score": 0.90,
        },
        {
            "text": sample_options["C"],
            "top": 725, "bottom": 774, "left": 186, "height": 49, "score": 0.89,
        },
        {
            "text": sample_options["D"],
            "top": 904, "bottom": 952, "left": 190, "height": 48, "score": 0.91,
        },
    ]
    labeled_text = engine._label_unlabeled_options(records)
    parsed = engine._parse_question(labeled_text or "")
    ok &= check("unlabeled options count", len(parsed.get("options", {})), 4)
    ok &= check("unlabeled options type", parsed.get("question_type"), "single_choice")
    ok &= check(
        "unlabeled options labels",
        list(parsed.get("options", {}).keys()),
        ["A", "B", "C", "D"],
    )

    # 两个“正确/错误”选项 -> 判断题
    ok &= check(
        "true/false pair",
        engine._detect_question_type(
            "下列说法是否正确？",
            {"A": "正确", "B": "错误"},
        ),
        "true_false",
    )

    # 四个选项里含“是否”，不能因为这个词判成判断题
    ok &= check(
        "four options with 是否",
        engine._detect_question_type(
            "你会先关注什么？",
            {
                "A": "这个建议能否减少步骤",
                "B": "这个建议是否容易解释",
                "C": "这个建议是否适合试点",
                "D": "这个建议会影响哪些相关方",
            },
        ),
        "single_choice",
    )

    # “哪些”类题目 -> 多选题
    ok &= check(
        "multiple choice",
        engine._detect_question_type(
            "下列哪些属于可再生能源？",
            {"A": "煤炭", "B": "风能", "C": "石油", "D": "天然气"},
        ),
        "multiple_choice",
    )

    # “哪一项”类题目 -> 单选题
    ok &= check(
        "single choice",
        engine._detect_question_type(
            "下列哪一项属于可再生能源？",
            {"A": "煤炭", "B": "风能", "C": "石油", "D": "天然气"},
        ),
        "single_choice",
    )

    # 没有选项、没有填空 -> 主观题
    ok &= check(
        "open ended",
        engine._detect_question_type("请简述风能作为可再生能源的两个优点。", {}),
        "open_ended",
    )

    ok &= check(
        "true/false stem without options",
        engine._detect_question_type("下列说法是否正确？", {}),
        "true_false",
    )

    print("ALL PASS" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
