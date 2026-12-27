"""选项序号的显示与解析辅助函数（第一个选项、第二个选项……）。"""
import re
from typing import Dict, Iterable, List, Optional

_CN_DIGITS = "零一二三四五六七八九"
_CN_VALUES = {char: index for index, char in enumerate(_CN_DIGITS)}


def number_to_cn(number: int) -> str:
    """把 1~99 转成中文数字。"""
    if not isinstance(number, int) or number <= 0:
        return str(number)
    if number < 10:
        return _CN_DIGITS[number]
    if number == 10:
        return "十"
    if number < 20:
        return "十" + (_CN_DIGITS[number % 10] if number % 10 else "")
    if number < 100:
        tens, ones = divmod(number, 10)
        return _CN_DIGITS[tens] + "十" + (_CN_DIGITS[ones] if ones else "")
    return str(number)


def cn_to_number(text: str) -> Optional[int]:
    """解析中文数字或阿拉伯数字。"""
    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if text == "两":
        return 2
    if "十" in text:
        left, right = text.split("十", 1)
        tens = _CN_VALUES.get(left, 1) if left else 1
        ones = _CN_VALUES.get(right, 0) if right else 0
        return tens * 10 + ones
    if len(text) == 1 and text in _CN_VALUES:
        return _CN_VALUES[text]
    return None


def option_ordinal(position: int) -> str:
    return f"第{number_to_cn(position)}个选项"


def _ordered_labels(labels: Iterable[str], options: Dict[str, str]) -> List[str]:
    keys = sorted(options.keys())
    ordered = []
    for key in keys:
        if key in labels and key not in ordered:
            ordered.append(key)
    return ordered


def _normalize_labels(labels) -> List[str]:
    if isinstance(labels, str):
        return [part for part in re.split(r'[,，、\s]+', labels) if part]
    return [str(part) for part in labels]


def labels_to_ordinal_phrase(labels, options: Dict[str, str]) -> str:
    """把内部标签（如 A,C）转成“第一个选项、第三个选项”。"""
    normalized = [label.upper() for label in _normalize_labels(labels)]
    ordered = _ordered_labels(normalized, options)
    return "、".join(
        option_ordinal(sorted(options).index(label) + 1) for label in ordered
    )


def option_lines_for_labels(labels, options: Dict[str, str]) -> List[str]:
    """返回“第三个选项：选项文字”这样的对照行。"""
    normalized = [label.upper() for label in _normalize_labels(labels)]
    ordered = _ordered_labels(normalized, options)
    lines = []
    for label in ordered:
        position = sorted(options).index(label) + 1
        lines.append(f"{option_ordinal(position)}：{options[label]}")
    return lines


def format_options_for_prompt(
    options: Dict[str, str], auto_labeled: bool
) -> str:
    """格式化发给模型的选项；无字母选项用第一个选项/第二个选项……。"""
    if not options:
        return "无选项"
    lines = []
    for position, key in enumerate(sorted(options.keys()), 1):
        value = options[key]
        if len(value) > 80:
            value = value[:77] + "..."
        if auto_labeled:
            lines.append(f"{option_ordinal(position)}：{value}")
        else:
            lines.append(f"{key}. {value}")
    return "\n".join(lines)
