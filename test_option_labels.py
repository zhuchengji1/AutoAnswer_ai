"""无字母选项时，答案使用“第一个选项/第二个选项”表述的测试。"""
from ai_solver import DeepSeekSolver
from main import CaptureThread
from option_labels import (
    format_options_for_prompt,
    labels_to_ordinal_phrase,
    option_lines_for_labels,
)


def main() -> int:
    options = {"A": "甲", "B": "乙", "C": "丙", "D": "丁"}
    solver = object.__new__(DeepSeekSolver)
    worker = CaptureThread()

    checks = []

    prompt_options = format_options_for_prompt(options, True)
    checks.append(("ordinal options", "第一个选项：甲" in prompt_options and "A." not in prompt_options))

    parsed = solver._parse_response(
        "答案：第三个选项\n解析：\n1. 第三个选项符合题意。",
        "single_choice", options, True,
    )
    checks.append(("parse single ordinal", parsed["answer"] == "C"))
    checks.append(("detail keeps ordinal", "第三个选项" in parsed["detail"]))

    parsed_multi = solver._parse_response(
        "答案：第一个选项、第三个选项\n解析：\n1. 理由",
        "multiple_choice", options, True,
    )
    checks.append(("parse multi ordinal", parsed_multi["answer"] == "A,C"))

    prompt = solver._build_prompt(
        "你会先关注什么？", prompt_options, "single_choice",
        "A. THIS_RAW_TEXT_SHOULD_NOT_APPEAR", True,
    )
    checks.append(("raw OCR hidden", "THIS_RAW_TEXT_SHOULD_NOT_APPEAR" not in prompt))
    checks.append(("prompt says ordinal", "第一个选项" in prompt))

    result = {
        "question_type": "single_choice",
        "options_auto_labeled": True,
        "options": options,
    }
    item = {"answer": "D"}
    checks.append(("display phrase", worker._answer_display(item, result) == "第四个选项：丁"))
    checks.append(
        ("selected line", worker._selected_option_lines(item, result) == ["第四个选项：丁"])
    )
    checks.append(
        ("multi phrase", labels_to_ordinal_phrase("A,C", options) == "第一个选项、第三个选项")
    )
    checks.append(("option lines", option_lines_for_labels("C", options) == ["第三个选项：丙"]))

    ok = True
    for name, passed in checks:
        print(("PASS" if passed else "FAIL") + " " + name)
        ok = ok and passed
    print("ALL PASS" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
