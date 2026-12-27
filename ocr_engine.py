"""
OCR engine module - RapidOCR (ONNX Runtime) text recognition.
Lightweight, no PaddlePaddle dependency, fast inference.
"""
import os
import re
import time
import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from config import (
    OCR_WATERMARK_GRAY,
    OCR_WATERMARK_METHOD,
    OCR_WATERMARK_MODE,
    OCR_WATERMARK_SATURATION,
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class OCREngine:
    """RapidOCR engine: ONNX Runtime backend, lightweight and fast."""

    CIRCLED_NUM_MAP: Dict[str, str] = {
        '①': '1', '②': '2', '③': '3', '④': '4', '⑤': '5',
        '⑥': '6', '⑦': '7', '⑧': '8', '⑨': '9', '⑩': '10',
        '⑪': '11', '⑫': '12', '⑬': '13', '⑭': '14', '⑮': '15',
        '⑯': '16', '⑰': '17', '⑱': '18', '⑲': '19', '⑳': '20',
    }
    CN_NUM_MAP: Dict[str, str] = {
        '一': '1', '二': '2', '三': '3', '四': '4', '五': '5',
        '六': '6', '七': '7', '八': '8', '九': '9', '十': '10',
    }
    OPTION_LINE_RE = re.compile(
        r'^\s*(?P<label>[A-Za-z]|\d{1,2}|[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]|'
        r'[一二三四五六七八九十])\s*[\.\、．:：\)）]\s*(?P<content>.+?)\s*$'
    )
    INLINE_LETTER_OPTION_RE = re.compile(
        r'(?<![A-Za-z0-9])(?P<label>[A-Z])\s*[\.\、．:：\)）]\s*'
    )
    FILL_BLANK_PATTERNS: List[str] = [
        r'_{2,}',
        r'（\s*）',
        r'\(\s*\)',
        r'【\s*】',
        r'\[\s*\]',
        r'____+',
    ]
    TRUE_FALSE_HINTS: Tuple[str, ...] = (
        '判断题', '判断下列', '判断以下', '判断该说法', '判断正误',
        '判断对错', '对错题', '是非题', '是否正确', '是否错误'
    )
    MULTI_CHOICE_RE = re.compile(
        r'((?<!最)多选|多项选择|不定项|可多选|可以多选|至少两项|至少两个|'
        r'两个以上|两个或两个以上|不少于两个|选择所有|选出所有|'
        r'哪些|哪几项|哪几种|正确的有|正确的包括|符合题意的有|'
        r'符合要求的有|全部选出|选出全部|'
        r'属于[^。？?]{0,20}的有)'
    )
    # 题号锚点：只认“第X题/第X/Y题/第X套”等结构，不认水印里的任意数字。
    QUESTION_NUMBER_PATTERNS = (
        re.compile(
            r'第\s*([0-9一二三四五六七八九十百]{1,3})\s*'
            r'[/／]\s*[0-9一二三四五六七八九十百]{1,3}\s*题'
        ),
        re.compile(
            r'第\s*([0-9一二三四五六七八九十百]{1,3})\s*题'
        ),
        re.compile(
            r'(?:题号|题目编号)\s*[：:]\s*([0-9一二三四五六七八九十百]{1,3})'
        ),
        re.compile(
            r'(?i)(?:question|q)\s*(\d{1,3})(?!\d)'
        ),
        re.compile(
            r'(?m)^\s*[（(]?(\d{1,3})[)）]?\s*[.、．)]\s*(?!\d)\S'
        ),
    )
    SET_NUMBER_PATTERNS = (
        re.compile(
            r'第\s*([0-9一二三四五六七八九十百]{1,3})\s*'
            r'(?:套|组|部分|卷)'
        ),
    )

    # 至少要有题目线索，避免把网站首页导航、答题卡面板当成题目。
    QUESTION_CUE_RE = re.compile(
        r'[?？]|哪|如何|怎么|怎样|为什么|为何|是否|判断|简述|评价|比较|计算|'
        r'分析|说明|阐述|论述|讨论|设计|提出|给出|列出|总结|回答|结合|根据|'
        r'谈谈|写出|写一篇|谈一下|'
        r'以下|下列|最(?:合适|恰当|可能|严谨|直接|需要|应该|合理|优|高|低|正确)|'
        r'正确|错误|说法|结论|_{2,}|'
        r'请(?:选择|判断|回答|简述|说明|分析|计算|结合|根据)'
    )
    JUDGMENT_OPTION_PAIRS: Tuple[Tuple[str, str], ...] = (
        ('正确', '错误'), ('对', '错'), ('是', '否'), ('√', '×'),
        ('true', 'false'), ('t', 'f'), ('正确', '不正确'), ('对', '不对'),
    )
    UI_NOISE_PATTERNS: Tuple[Any, ...] = (
        re.compile(r'^\s*\d{1,3}\s*/\s*\d{1,3}\s*题?\s*$'),
        re.compile(r'^\s*/\s*\d{1,3}\s*题?\s*$'),
        re.compile(r'^\s*\d{1,2}:\d{2}(?::\d{2})?\s*$'),
        re.compile(r'^\s*(?:剩余时间|倒计时|距结束)[:：]?\s*\d{1,2}:\d{2}(?::\d{2})?\s*$'),
        # 常见在线笔试页面框架/提交栏，避免混进题干或最后一个选项
        re.compile(r'^\s*第\s*\d+\s*[/／]\s*\d+\s*题(?:\s*[·•・].*)?\s*$'),
        re.compile(r'^\s*第\s*\d+\s*套\s*[/／].*$'),
        re.compile(r'^\s*单选\s*[·•・]\s*\d+\s*分\s*$'),
        re.compile(r'^\s*题型参考.*$'),
        re.compile(r'^\s*(?:进度保存在当前浏览器|提交并进入下一题|提交本套|开始第二套|下载答卷和正确答案|请先选择一个答案).*$'),
        re.compile(r'^\s*搜\s*公司\s*[/／]\s*岗位\s*[/／]\s*城市\s*$'),
        re.compile(r'^\s*[■□◆◇●○]*\s*答题卡(?:[·•].*)?\s*$'),
        re.compile(r'^\s*(?:笔试题库|面试高频题|考试题库|首页|返回专题)\s*$'),
        re.compile(r'^\s*产品经理进阶笔试\s*$'),
        re.compile(r'^\s*产品经理高阶笔试\s*$'),
        re.compile(r'^\s*产品决策卷\s*$'),
        re.compile(r'^\s*题中业务与数据均为模拟[。.]?\s*$'),
        # 顶部用户名/学号一类的单行标识（本测验中用作用户名水印）
        re.compile(r'^\s*[\u4e00-\u9fff]{2,8}\d{6,}[A-Za-z0-9]*\s*$'),
    )
    QUESTION_END_RE = re.compile(
        r'[?？]\s*$|[：:]\s*$|[（(]\s*[）)]\s*[。.]?\s*$|'
        r'(?:正确的是|正确的有|错误的是|不正确的是|符合题意的是|'
        r'符合题意的有|请选择|选出|属于|不属于|包括|不包括)\s*$'
    )
    OPTION_PATTERNS: Dict[str, List[str]] = {
        'A': [
            r'A[．、.、:：]\s*(.+?)(?=(?:[B-D][．、.、:：]|\Z))',
            r'A[）)]\s*(.+?)(?=(?:[B-D][）)]|\Z))',
            r'A\s{2,}(.+?)(?=(?:[B-D]\s{2,}|\Z))',
            r'①\s*[Aa]\.?\s*(.+?)(?=(?:②\s*[Bb]|\Z))',
        ],
        'B': [
            r'B[．、.、:：]\s*(.+?)(?=(?:[C-D][．、.、:：]|\Z))',
            r'B[）)]\s*(.+?)(?=(?:[C-D][）)]|\Z))',
            r'B\s{2,}(.+?)(?=(?:[C-D]\s{2,}|\Z))',
            r'②\s*[Bb]\.?\s*(.+?)(?=(?:③\s*[Cc]|\Z))',
        ],
        'C': [
            r'C[．、.、:：]\s*(.+?)(?=(?:D[．、.、:：]|\Z))',
            r'C[）)]\s*(.+?)(?=(?:D[）)]|\Z))',
            r'C\s{2,}(.+?)(?=(?:D\s{2,}|\Z))',
            r'③\s*[Cc]\.?\s*(.+?)(?=(?:④\s*[Dd]|\Z))',
        ],
        'D': [
            r'D[．、.、:：]\s*(.+?)(?=\Z)',
            r'D[）)]\s*(.+?)(?=\Z)',
            r'D\s{2,}(.+?)(?=\Z)',
            r'④\s*[Dd]\.?\s*(.+?)(?=\Z)',
        ]
    }

    QUESTION_CLEAN_PATTERNS: List[Tuple[str, str]] = [
        (r'^\s*[*＊]+\s*', ''),
        (r'^\d+[\.\u3001\uff0e\uff1a:：\s]*', ''),
        (r'^[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e]+[\.\u3001\uff0e\uff1a:：\s]*', ''),
        (r'^(\u9898\u76ee|\u95ee\u9898|\u8bf7\u56de\u7b54)'
         r'[\uff1a:]?\s*', ''),
        (r'^\s*第\s*\d{1,3}\s*题[.．、:：]?\s*', ''),
        (r'^\s*[（(]\s*\d{1,3}\s*[)）]\s*', ''),
        (r'^\s*', ''),
        (r'\s*$', ''),
    ]
    # 用于把同一画面中的多道题拆开：题号行、必答题星号、第N题等
    QUESTION_START_PATTERNS: List[Any] = [
        re.compile(r'^\s*[*＊]+\s*\S'),
        re.compile(r'^\s*第\s*\d{1,3}\s*题'),
        re.compile(r'^\s*\d{1,3}\s*[.．、]\s*\S'),
        re.compile(r'^\s*[（(]\s*\d{1,3}\s*[)）]\s*\S'),
        re.compile(r'^\s*\d{1,3}\s*[）)]\s*\S'),
    ]

    def __init__(self, use_gpu: bool = False, lang: str = 'ch',
                 show_log: bool = True) -> None:
        self.ocr: Any = None
        self.use_gpu = use_gpu
        self.lang = lang
        self._show_log = show_log
        if not show_log:
            logging.getLogger('rapidocr_onnxruntime').setLevel(logging.WARNING)
        self._init_model()

    def _init_model(self) -> None:
        try:
            logger.info("Loading RapidOCR [ONNX Runtime]...")
            from rapidocr_onnxruntime import RapidOCR  # pylint: disable=import-outside-toplevel

            self.ocr = RapidOCR()

            # Warm-up with a blank image
            warm = np.zeros((60, 120, 3), dtype=np.uint8)
            warm[:] = 255
            _ = self.ocr(warm)
            logger.info("OCR model warm-up completed")

            logger.info("RapidOCR loaded successfully")
        except ImportError as exc:
            logger.error("RapidOCR import failed: %s", exc)
            raise ImportError(
                "pip install rapidocr_onnxruntime"
            ) from exc
        except Exception as exc:
            logger.error("RapidOCR init failed: %s", exc)
            raise RuntimeError(
                "OCR engine init failed: %s" % exc
            ) from exc

    def recognize(self, image: Any) -> Dict[str, Any]:
        try:
            img_array = self._prepare_image(image)
            if img_array is None:
                return self._empty_result("unsupported image type")

            original_array = img_array
            img_for_ocr, cleaned_watermark = self._prepare_for_ocr(img_array)
            t0 = time.time()
            result, _ = self.ocr(img_for_ocr)
            t1 = time.time()

            working_image = img_for_ocr
            records, parsed = self._single_records_and_parse(result)
            if cleaned_watermark and (
                not records or parsed is None or not parsed.get("is_valid")
            ):
                logger.info("水印清理后识别无效，回退原图重试")
                working_image = original_array
                result, _ = self.ocr(original_array)
                records, parsed = self._single_records_and_parse(result)
            # 水印遮挡可能让某条选项漏检（例如只剩 3 个选项）。
            # 这时放大 1.5 倍重跑一次，通常能恢复漏掉的选项。
            if (
                records and parsed is not None
                and parsed.get("question_type") in (
                    "single_choice", "multiple_choice", "choice"
                )
                and len(parsed.get("options") or {}) < 4
            ):
                for scale in (1.5, 2.0):
                    upscaled = Image.fromarray(working_image).resize(
                        (
                            int(working_image.shape[1] * scale),
                            int(working_image.shape[0] * scale),
                        ),
                        Image.Resampling.LANCZOS,
                    )
                    up_result, _ = self.ocr(np.array(upscaled))
                    up_records, up_parsed = self._single_records_and_parse(
                        up_result
                    )
                    if up_parsed is not None and len(
                        up_parsed.get("options") or {}
                    ) > len(parsed.get("options") or {}):
                        logger.info(
                            "选项数量不足，放大 %.1f 倍后恢复为 %d 个选项",
                            scale, len(up_parsed.get("options") or {}),
                        )
                        records, parsed = up_records, up_parsed
                    if len(parsed.get("options") or {}) >= 4:
                        break
            t2 = time.time()

            if not records or parsed is None:
                if not result:
                    logger.info("OCR: %.2fs -> no text", t1 - t0)
                    return self._empty_result("no text detected")
                logger.info("OCR: %.2fs extract: %.2fs -> low confidence",
                            t1 - t0, t2 - t1)
                return self._empty_result("text confidence too low")

            t3 = time.time()
            avg_confidence = sum(record['score'] for record in records) / len(records)
            parsed["confidence"] = avg_confidence
            logger.info(
                "OCR: inference=%.2fs extract=%.2fs parse=%.3fs | "
                "%d lines conf=%.2f%s",
                t1 - t0, t2 - t1, t3 - t2,
                len(records), avg_confidence,
                " | 水印清理" if cleaned_watermark else "",
            )
            return parsed
        except Exception as exc:
            logger.error("OCR recognition error: %s", exc)
            return self._empty_result(str(exc))

    def recognize_questions(self, image: Any) -> List[Dict[str, Any]]:
        """识别一帧中的多道题；按题号/星号等标记拆分后分别解析。"""
        try:
            img_array = self._prepare_image(image)
            if img_array is None:
                return []

            original_array = img_array
            img_for_ocr, cleaned_watermark = self._prepare_for_ocr(img_array)
            t0 = time.time()
            result, _ = self.ocr(img_for_ocr)
            t1 = time.time()

            def parse_variant(ocr_result):
                lines = self._extract_sorted_lines(ocr_result)
                if not lines:
                    return [], 0, []
                blocks = self._split_question_blocks(lines)
                questions: List[Dict[str, Any]] = []
                for block in blocks:
                    block_text = '\n'.join(block)
                    parsed = self._parse_question(block_text)
                    parsed['question_anchor'] = self._extract_question_anchor(
                        block_text
                    )
                    if parsed.get('is_valid'):
                        questions.append(parsed)
                if not questions:
                    text = '\n'.join(lines)
                    parsed = self._parse_question(text)
                    parsed['question_anchor'] = self._extract_question_anchor(text)
                    if parsed.get('is_valid'):
                        questions.append(parsed)
                return questions, len(lines), len(blocks)

            questions, line_count, block_count = parse_variant(result)
            if cleaned_watermark and not questions:
                logger.info("水印清理后未识别出题目，回退原图重试")
                result, _ = self.ocr(original_array)
                questions, line_count, block_count = parse_variant(result)
            if not line_count:
                logger.info("OCR multi: %.2fs -> no text", t1 - t0)
                return []
            logger.info(
                "OCR multi: %.2fs, %d lines -> %d blocks, %d questions%s",
                t1 - t0, line_count, block_count, len(questions),
                " | 水印清理" if cleaned_watermark else "",
            )
            return questions
        except Exception as exc:
            logger.error("OCR multi recognition error: %s", exc)
            return []

    def recognize_case(
        self, image: Any, panel_ratios: Tuple[float, float] = (0.29, 0.70)
    ) -> Dict[str, Any]:
        """识别案例协作页：按左/中/右三栏分别输出文字。"""
        try:
            img_array = self._prepare_image(image)
            if img_array is None:
                return self._empty_case_result("unsupported image type")

            original_array = img_array
            img_for_ocr, cleaned_watermark = self._prepare_for_ocr(img_array)
            t0 = time.time()
            result, _ = self.ocr(img_for_ocr)
            t1 = time.time()
            records = self._extract_line_records(result)
            if cleaned_watermark and not records:
                logger.info("水印清理后案例页无文字，回退原图重试")
                result, _ = self.ocr(original_array)
                records = self._extract_line_records(result)
            if not records:
                logger.info("OCR case: %.2fs -> no text", t1 - t0)
                return self._empty_case_result("no text detected")

            width = img_array.shape[1]
            split_left = width * panel_ratios[0]
            split_right = width * panel_ratios[1]
            panel_records: Dict[str, List[Dict[str, Any]]] = {
                "question": [], "chat": [], "draft": []
            }
            for record in records:
                center = (record['left'] + record.get('right', record['left'])) / 2
                if center < split_left:
                    name = "question"
                elif center < split_right:
                    name = "chat"
                else:
                    name = "draft"
                panel_records[name].append(record)

            panels = {
                name: '\n'.join(record['text'] for record in items)
                for name, items in panel_records.items()
            }
            avg_confidence = sum(record['score'] for record in records) / len(records)
            logger.info(
                "OCR case: %.2fs, %d lines -> question %d, chat %d, draft %d",
                t1 - t0, len(records),
                len(panel_records["question"]),
                len(panel_records["chat"]),
                len(panel_records["draft"]),
            )
            return {
                "panels": panels,
                "raw_text": panels["question"] + "\n\n" + panels["chat"]
                            + "\n\n" + panels["draft"],
                "line_count": len(records),
                "confidence": avg_confidence,
                "question_type": "case_collab",
                "is_valid": bool(panels["question"].strip()),
            }
        except Exception as exc:
            logger.error("OCR case recognition error: %s", exc)
            return self._empty_case_result(str(exc))

    def _empty_case_result(self, reason: str) -> Dict[str, Any]:
        return {
            "panels": {"question": "", "chat": "", "draft": ""},
            "raw_text": "",
            "line_count": 0,
            "confidence": 0.0,
            "question_type": "case_collab",
            "is_valid": False,
            "error": reason,
        }

    def _extract_line_records(self, ocr_result: Any) -> List[Dict[str, Any]]:
        """把 OCR 结果转成带坐标的行记录，用于无标签选项的版面分析。"""
        if not ocr_result:
            return []
        records = []
        for item in ocr_result:
            if not (isinstance(item, (list, tuple)) and len(item) >= 3):
                continue
            try:
                box = item[0]
                text = str(item[1]).strip()
                score = float(item[2])
                xs = [float(point[0]) for point in box]
                ys = [float(point[1]) for point in box]
            except (TypeError, ValueError, IndexError):
                continue
            if not text or score <= 0.2:
                continue
            top = min(ys)
            bottom = max(ys)
            left = min(xs)
            right = max(xs)
            records.append({
                'text': text,
                'score': score,
                'top': top,
                'bottom': bottom,
                'left': left,
                'right': right,
                'height': max(bottom - top, 1.0),
            })
        records.sort(key=lambda row: (row['top'], row['left']))
        return records

    def _extract_sorted_lines(self, ocr_result: Any) -> List[str]:
        """把 OCR 结果按从上到下、从左到右排序，便于拆分多道题。"""
        return [record['text'] for record in self._extract_line_records(ocr_result)]

    def _is_question_start(self, line: str) -> bool:
        return any(pattern.match(line) for pattern in self.QUESTION_START_PATTERNS)

    def _split_question_blocks(self, lines: List[str]) -> List[List[str]]:
        starts = [
            index for index, line in enumerate(lines)
            if self._is_question_start(line)
        ]
        if not starts:
            return [lines]

        blocks = []
        for position, start in enumerate(starts):
            end = starts[position + 1] if position + 1 < len(starts) else len(lines)
            block = lines[start:end]
            if block:
                blocks.append(block)
        return blocks

    def _is_ui_noise_line(self, text: str) -> bool:
        stripped = (text or '').strip()
        return any(
            pattern.match(stripped) for pattern in self.UI_NOISE_PATTERNS
        )

    def _group_records_by_gap(
        self, records: List[Dict[str, Any]]
    ) -> List[List[Dict[str, Any]]]:
        if not records:
            return []
        heights = sorted(record['height'] for record in records)
        median_height = heights[len(heights) // 2]
        threshold = max(median_height * 0.75, 2.0)
        groups: List[List[Dict[str, Any]]] = []
        current: List[Dict[str, Any]] = []
        previous: Optional[Dict[str, Any]] = None
        for record in records:
            if current and previous is not None:
                gap = record['top'] - previous['bottom']
                if gap >= threshold:
                    groups.append(current)
                    current = []
            current.append(record)
            previous = record
        if current:
            groups.append(current)
        return groups

    def _find_option_start_index(
        self, records: List[Dict[str, Any]]
    ) -> Optional[int]:
        if len(records) < 3:
            return None
        # 以题干末尾的问号、冒号、括号空格或提示语作为题干/选项的分界。
        # 取最后一个分界标记，避免题干里出现多个问句时切得太早。
        candidates = [
            index for index in range(0, len(records) - 2)
            if self.QUESTION_END_RE.search(records[index]['text'].strip())
        ]
        if candidates:
            return candidates[-1] + 1

        # 没有明确的结束标点时，用版面大间距兜底：第一块视为题干。
        groups = self._group_records_by_gap(records)
        if len(groups) >= 2:
            return len(groups[0])
        return None

    def _strip_option_prefix(self, text: str) -> str:
        return re.sub(r'^\s*[○◯●□☐☑✓✔√×•·]+\s*', '', text).strip()

    def _label_unlabeled_options(
        self, records: List[Dict[str, Any]]
    ) -> Optional[str]:
        """识别没有 A/B/C/D 标签的选项，按版面顺序补上 A/B/C/D。"""
        if len(records) < 3:
            return None
        option_start = self._find_option_start_index(records)
        if option_start is None or option_start >= len(records):
            return None
        stem_records = records[:option_start]
        option_records = records[option_start:]
        if not stem_records or len(option_records) < 2:
            return None
        stem_text = '\n'.join(record['text'] for record in stem_records).strip()
        if not stem_text:
            return None

        groups = self._group_records_by_gap(option_records)
        if len(groups) < 2:
            # 选项之间没有明显行距时，逐行当选项处理。
            groups = [[record] for record in option_records]
        if len(groups) < 2 or len(groups) > 8:
            return None

        option_lines = []
        for index, group in enumerate(groups):
            content = ' '.join(record['text'].strip() for record in group).strip()
            content = self._strip_option_prefix(content)
            if not content:
                return None
            label = chr(ord('A') + index)
            option_lines.append(f"{label}. {content}")
        return stem_text + '\n' + '\n'.join(option_lines)

    def _parse_single_records(
        self, records: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        text = '\n'.join(record['text'] for record in records)
        parsed = self._parse_question(text)
        if parsed.get('options'):
            return parsed

        labeled_text = self._label_unlabeled_options(records)
        if not labeled_text:
            return parsed
        labeled = self._parse_question(labeled_text)
        if len(labeled.get('options') or {}) >= 2:
            labeled['options_auto_labeled'] = True
            logger.debug(
                "OCR single: assigned %d option labels to unlabeled rows",
                len(labeled['options'])
            )
            return labeled
        return parsed

    def _prepare_image(self, image: Any) -> Optional[np.ndarray]:
        try:
            if isinstance(image, Image.Image):
                img_array = np.array(image)
            elif isinstance(image, np.ndarray):
                img_array = image
            else:
                return None
            if len(img_array.shape) == 2:
                img_array = np.stack([img_array] * 3, axis=-1)
            elif img_array.shape[-1] == 4:
                img_array = img_array[:, :, :3]
            return img_array
        except Exception as exc:
            logger.error("Image conversion failed: %s", exc)
            return None

    @staticmethod
    def _gray_stats(img_array: np.ndarray):
        rgb = img_array[:, :, :3].astype(np.int16)
        gray = rgb.mean(axis=2)
        chroma = rgb.max(axis=2) - rgb.min(axis=2)
        return gray, chroma

    def _should_clean_gray_watermark(self, img_array: np.ndarray) -> bool:
        mode = str(OCR_WATERMARK_MODE or "auto").strip().lower()
        if mode == "off":
            return False
        if mode == "always":
            return True
        gray, chroma = self._gray_stats(img_array)
        # 深色主题页面不做擦白，避免把浅色正文一起扔掉
        if float(np.median(gray)) < 160:
            return False
        threshold = float(OCR_WATERMARK_GRAY)
        saturation = float(OCR_WATERMARK_SATURATION)
        light = (
            (gray >= max(0.0, threshold - 90.0))
            & (gray < 250.0)
            & (chroma <= saturation)
        )
        dark = gray < 110.0
        light_fraction = float(light.mean())
        dark_fraction = float(dark.mean())
        suspicious = (
            light_fraction >= 0.020
            and light_fraction >= max(dark_fraction * 0.80, 0.020)
        )
        if suspicious:
            logger.debug(
                "检测到疑似浅灰水印: 浅灰占比 %.3f, 深色占比 %.3f",
                light_fraction, dark_fraction,
            )
        return suspicious

    def _clean_gray_watermark(self, img_array: np.ndarray) -> np.ndarray:
        gray, chroma = self._gray_stats(img_array)
        threshold = float(OCR_WATERMARK_GRAY)
        if str(OCR_WATERMARK_METHOD or "threshold").lower() == "otsu":
            try:
                import cv2  # pylint: disable=import-outside-toplevel
                gray_u8 = np.clip(gray, 0, 255).astype(np.uint8)
                otsu_value, _ = cv2.threshold(
                    gray_u8, 0, 255,
                    cv2.THRESH_BINARY + cv2.THRESH_OTSU,
                )
                threshold = min(threshold, float(otsu_value))
            except ImportError:
                logger.warning("OpenCV 不可用，灰色水印改用固定阈值")
        mask = (
            (gray >= threshold)
            & (chroma <= float(OCR_WATERMARK_SATURATION))
        )
        cleaned = img_array.copy()
        cleaned[mask] = 255
        return cleaned

    def _prepare_for_ocr(self, img_array: np.ndarray):
        if not self._should_clean_gray_watermark(img_array):
            return img_array, False
        return self._clean_gray_watermark(img_array), True

    def _extract_question_anchor(self, text: str) -> str:
        """提取“套+题号”锚点，例如第1套第3题 -> set1|q3。

        只匹配带“第…题/第X/Y题/题号”或行首编号的题号，用户名水印里的
        手机号/学号不会命中；找不到时返回空串，由主程序退回内容特征。
        """
        if not text:
            return ""
        set_number = ""
        for pattern in self.SET_NUMBER_PATTERNS:
            match = pattern.search(text)
            if match:
                set_number = match.group(1)
                break
        question_number = ""
        for pattern in self.QUESTION_NUMBER_PATTERNS:
            match = pattern.search(text)
            if match:
                question_number = match.group(1)
                break
        if not question_number:
            return ""
        if set_number:
            return f"set{set_number}|q{question_number}"
        return f"q{question_number}"

    def _single_records_and_parse(self, ocr_result: Any):
        records = self._extract_line_records(ocr_result)
        raw_text = '\n'.join(record['text'] for record in records)
        anchor = self._extract_question_anchor(raw_text)
        records = [
            record for record in records
            if not self._is_ui_noise_line(record['text'])
        ]
        if not records:
            return [], None
        parsed = self._parse_single_records(records)
        if parsed is not None:
            parsed['question_anchor'] = anchor
        return records, parsed

    def _extract_texts(self, ocr_result: Any
                       ) -> Tuple[List[str], List[float]]:
        """
        RapidOCR returns a list of lists:
        [[box_coords, text, confidence], ...]
        e.g. [[[x1,y1],[x2,y2],[x3,y3],[x4,y4]], "识别文字", 0.95]
        """
        texts: List[str] = []
        confidences: List[float] = []
        if not ocr_result:
            return texts, confidences
        for item in ocr_result:
            # Each item is [box, text, score]
            if isinstance(item, (list, tuple)) and len(item) >= 3:
                text = str(item[1])
                score = float(item[2])
                if score > 0.2:
                    texts.append(text)
                    confidences.append(score)
        return texts, confidences

    def _parse_question(self, text: str) -> Dict[str, Any]:
        if not text:
            return self._empty_result("text is empty")
        lines = self._normalize_lines(text)
        text = '\n'.join(lines)

        options, option_start_index = self._extract_options_from_lines(lines)
        if options:
            # 题号（如“1.”“2.”）也会匹配选项行，尤其当题干分行书写时。
            # 若同时存在字母选项 A/B/C/D，字母选项才是真正的选项；
            # 此时把首个字母选项之前的内容全部视为题干。
            letter_options = {
                key: value for key, value in options.items() if key.isalpha()
            }
            if letter_options:
                options = letter_options
                for index, line in enumerate(lines):
                    match = self.OPTION_LINE_RE.match(line)
                    if not match:
                        continue
                    label = self._normalize_option_label(match.group("label"))
                    if label.isalpha():
                        option_start_index = index
                        break
            elif len(options) == 1 and next(iter(options)).isdigit():
                # 只有一条“1. 请简述……”时，它更可能是题号而不是唯一选项，
                # 应作为主观题/开放题处理。
                options = {}
                option_start_index = len(lines)

        if options:
            question = self._extract_question_from_lines(
                lines, option_start_index
            )
        else:
            options = self._extract_inline_options(text)
            question = self._extract_question(text, options)

        question = self._clean_question(question)
        question_type = self._detect_question_type(question, options)
        return {
            "question": question[:300],
            "options": options,
            "raw_text": text,
            "question_type": question_type,
            "is_valid": self._is_valid_question(question, options, question_type),
            "confidence": 0.0,
        }

    def _normalize_lines(self, text: str) -> List[str]:
        lines: List[str] = []
        for line in text.split('\n'):
            cleaned = re.sub(r'[^\S\n]+', ' ', line).strip()
            # 单选框在 OCR 里可能识别成“（”/“）”、“○”等前缀，
            # 例如“（ ）C. …”或“）D. …”，先去掉标签前的符号再解析选项。
            cleaned = re.sub(
                r'^[\(\)（）\[\]【】<>《》〈〉○◯●□☐☑✓✔√×•·\s]+'
                r'(?=[A-Za-z]\s*[\.、．:：\)）])',
                '', cleaned
            ).strip()
            # 单选框的圆圈在 OCR 中偶尔会被识别成 Q/O/0，位于 “A.” 前，
            # 例如“QD. 选项内容”或“OA. 选项内容”。
            cleaned = re.sub(
                r'^[QO0o]\s*(?=[A-D]\s*[.、．:：])', '', cleaned
            ).strip()
            # 另一种单选框残留：上一行的标签被带回本行，例如“C）D. 选项”。
            cleaned = re.sub(
                r'^[A-D]\s*[）)]\s*(?=[A-D]\s*[.、．:：])', '', cleaned
            ).strip()
            if cleaned:
                lines.append(cleaned)
        return lines

    def _normalize_option_label(self, label: str) -> str:
        label = label.strip()
        if label in self.CIRCLED_NUM_MAP:
            return self.CIRCLED_NUM_MAP[label]
        if label in self.CN_NUM_MAP:
            return self.CN_NUM_MAP[label]
        if label.isalpha():
            return label.upper()
        return label

    def _extract_options_from_lines(
        self, lines: List[str]
    ) -> Tuple[Dict[str, str], int]:
        options: Dict[str, str] = {}
        current_label: Optional[str] = None
        option_start_index = len(lines)

        for index, line in enumerate(lines):
            match = self.OPTION_LINE_RE.match(line)
            if match:
                label = self._normalize_option_label(match.group('label'))
                content = match.group('content').strip()
                if option_start_index == len(lines):
                    option_start_index = index
                if content:
                    options[label] = content[:200]
                    current_label = label
                continue

            if current_label and option_start_index < len(lines):
                options[current_label] = (
                    options[current_label] + ' ' + line
                )[:200]

        return options, option_start_index

    def _extract_inline_options(self, text: str) -> Dict[str, str]:
        options: Dict[str, str] = {}
        matches = list(self.INLINE_LETTER_OPTION_RE.finditer(text))
        if len(matches) < 2:
            for letter in ['A', 'B', 'C', 'D']:
                option_content = self._extract_option(text, letter)
                if option_content:
                    options[letter] = option_content[:200].strip()
            return options

        for index, match in enumerate(matches):
            label = match.group('label').upper()
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            content = text[start:end].strip(" \n\t,，;；")
            if content:
                options[label] = content[:200]
        return options

    def _extract_option(self, text: str, letter: str) -> Optional[str]:
        patterns = self.OPTION_PATTERNS.get(letter, [])
        for pattern in patterns:
            try:
                match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
                if match:
                    content = match.group(1).strip()
                    if content and len(content) >= 1:
                        return content
            except re.error as exc:
                logger.warning("Regex error: %s", exc)
                continue
        return None

    def _extract_question(self, text: str,
                          options: Dict[str, str]) -> str:
        if not options:
            return text
        first_pos = len(text)
        for label in options:
            pattern = re.compile(
                r'(?<![A-Za-z0-9])%s\s*[\.\、．:：\)）]' % re.escape(label),
                re.IGNORECASE
            )
            match = pattern.search(text)
            if match and match.start() < first_pos:
                first_pos = match.start()
        if first_pos < len(text):
            question = text[:first_pos].strip()
        else:
            question = text
        return self._clean_question(question)

    def _extract_question_from_lines(
        self, lines: List[str], option_start_index: int
    ) -> str:
        if option_start_index <= 0:
            return '\n'.join(lines)
        return '\n'.join(lines[:option_start_index]).strip()

    def _clean_question(self, question: str) -> str:
        for pat, replacement in self.QUESTION_CLEAN_PATTERNS:
            question = re.sub(pat, replacement, question,
                              flags=re.IGNORECASE)
        return question.strip()

    def _detect_question_type(
        self, question: str, options: Dict[str, str]
    ) -> str:
        # 题型只根据题干和选项判断，不能把选项里的“是否”等词当成判断题线索。
        if self._is_true_false_question(question, options):
            return "true_false"
        if self._is_fill_blank_question(question, options):
            return "fill_blank"
        if options:
            if self._is_multiple_choice_question(question):
                return "multiple_choice"
            return "single_choice"
        return "open_ended"

    def _options_are_judgment(self, options: Dict[str, str]) -> bool:
        if len(options) != 2:
            return False
        values = [
            re.sub(r'[\s。，,.、；;:：!！?？()（）]', '', value).lower()
            for value in options.values()
        ]
        if len(values) != 2 or not all(values):
            return False
        value_set = set(values)
        for first, second in self.JUDGMENT_OPTION_PAIRS:
            if first.lower() in value_set and second.lower() in value_set:
                return True
        return False

    def _is_true_false_question(
        self, question: str, options: Dict[str, str]
    ) -> bool:
        # 超过两个选项时不可能是判断题；示例中四个选项里的“是否”
        # 不能触发判断题，否则会被误判成 true_false。
        if len(options) > 2:
            return False
        if len(options) == 2 and self._options_are_judgment(options):
            return True
        if any(hint in question for hint in self.TRUE_FALSE_HINTS):
            return True
        if not options and re.search(r'(是否正确|是否错误|判断对错|判断正误)', question):
            return True
        return False

    def _is_multiple_choice_question(self, question: str) -> bool:
        text = re.sub(r'\s+', '', question or '')
        if not text:
            return False
        # 明确写着“单选题”时优先按单选处理。
        if any(hint in text for hint in ('单选题', '单项选择', '单选')):
            return False
        return bool(self.MULTI_CHOICE_RE.search(text))

    def _is_fill_blank_question(
        self, question: str, options: Dict[str, str]
    ) -> bool:
        if options:
            return False
        if '填空题' in question or '填空' in question:
            return True
        return any(
            re.search(pattern, question)
            for pattern in self.FILL_BLANK_PATTERNS
        )

    def _is_valid_question(
        self, question: str, options: Dict[str, str], question_type: str
    ) -> bool:
        question_length = len(question.replace('\n', '').strip())
        if question_type != "true_false":
            # 网站首页、答题卡、导航栏等页面没有真正的题目线索，
            # 但 OCR 仍可能把导航按钮当成题干或选项。这里直接拦截。
            if not self.QUESTION_CUE_RE.search(question):
                return False
        if question_type in ("single_choice", "multiple_choice", "choice"):
            return question_length >= 4 and len(options) >= 2
        if question_type == "true_false":
            return question_length >= 4
        if question_type in ("fill_blank", "open_ended"):
            return question_length >= 6
        return question_length >= 6 or len(options) >= 2

    def _empty_result(self, reason: str) -> Dict[str, Any]:
        return {
            "question": "",
            "options": {},
            "raw_text": "",
            "question_type": "unknown",
            "is_valid": False,
            "confidence": 0.0,
            "question_anchor": "",
            "error": reason
        }

    def get_version_info(self) -> Dict[str, Any]:
        try:
            import rapidocr_onnxruntime  # pylint: disable=import-outside-toplevel
            return {
                "rapidocr_version": getattr(
                    rapidocr_onnxruntime, '__version__', 'unknown'
                ),
                "ocr_type": "RapidOCR (ONNX Runtime)",
                "language": self.lang,
                "gpu_enabled": self.use_gpu
            }
        except Exception as exc:
            logger.warning("Get version failed: %s", exc)
            return {"error": str(exc)}


if __name__ == "__main__":
    print("=" * 50)
    print("RapidOCR Fast Mode Test")
    print("=" * 50)
    try:
        engine = OCREngine(use_gpu=False, lang='ch')
        info = engine.get_version_info()
        print("\nEngine version: %s" % info)
        test_path = "test_question.png"
        if os.path.exists(test_path):
            print("\nRecognizing: %s" % test_path)
            img = Image.open(test_path)
            result = engine.recognize(img)
            print("\nResult:")
            q_text = str(result['question'])[:50]
            print("  question: %s..." % q_text)
            print("  options: %s" % result['options'])
            print("  valid: %s" % result['is_valid'])
            print("  confidence: %.3f" % result.get('confidence', 0))
        else:
            print("\nTest file not found: %s" % test_path)
    except Exception as exc:
        print("\nTest failed: %s" % exc)
