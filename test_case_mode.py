"""案例分析页模式测试（不联网、不启动摄像头）。"""
import os
import tempfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np

import case_memory
case_memory.STATE_FILE = os.path.join(
    tempfile.gettempdir(), "autoanswer_case_state_test.json"
)

# 先导入 main：它会先加载 onnxruntime，再加载 PyQt5，避免 Windows 下的访问冲突。
from main import (
    CaptureThread, extract_case_task, looks_like_case_page_text,
    parse_case_round,
)
from PyQt5.QtWidgets import QApplication

import main as main_module
from ai_solver import DeepSeekSolver
from config import AUTO_START_SCANNING, SCAN_ONLY_WHEN_TARGET_FOREGROUND
from ocr_engine import OCREngine
from overlay import AnswerOverlay


def test_ocr_panels() -> bool:
    class FakeOCR:
        def __call__(self, img):
            return ([
                [[[0, 0], [100, 0], [100, 20], [0, 20]], "左侧题目", 0.99],
                [[[400, 0], [500, 0], [500, 20], [400, 20]], "中间对话", 0.99],
                [[[800, 0], [900, 0], [900, 20], [800, 20]], "右侧草稿", 0.99],
            ], None)

    engine = object.__new__(OCREngine)
    engine.ocr = FakeOCR()
    result = engine.recognize_case(
        np.zeros((30, 1000, 3), dtype=np.uint8), (0.3, 0.7)
    )
    ok = (
        result["is_valid"]
        and result["panels"]["question"] == "左侧题目"
        and result["panels"]["chat"] == "中间对话"
        and result["panels"]["draft"] == "右侧草稿"
    )
    print("ocr panels:", "PASS" if ok else "FAIL", result["panels"])
    return ok


def test_solver_case_output() -> bool:
    solver = object.__new__(DeepSeekSolver)
    page = "【左侧：题目/案例】\n测试案例\n【中间：AI协作区对话】\nAI：你怎么看？"
    collecting_meta = {"round": 4, "total": 5}
    prompt = solver._build_prompt(
        page, "无选项", "case_collab", "", False, collecting_meta
    )
    result = solver._parse_response(
        "【当前分析（待验证）】\n现象A\n"
        "【还缺的数据】\n1. 入口拆分\n"
        "【可追问的思考问题】\n1. 哪个假设最关键？\n"
        "【本轮提问模板】\n请按入口拆分曝光和点击，并判断哪个假设最值得先验证。\n"
        "【状态记忆】\n已确认：入口转化低；已选：反证；待补：入口拆分。",
        "case_collab", {}, False, collecting_meta,
    )
    final_meta = {"round": 5, "total": 5}
    final_prompt = solver._build_prompt(
        page, "无选项", "case_collab", "", False, final_meta
    )
    final_result = solver._parse_response(
        "【最终判断】\n核心问题：入口转化低。\n下一步：拆分入口。",
        "case_collab", {}, False, final_meta,
    )
    ok = (
        "【当前分析（待验证）】" in prompt
        and "【可追问的思考问题】" in prompt
        and "【本轮提问模板】" in prompt
        and "【状态记忆】" in prompt
        and "整体提问架构" in prompt
        and "本轮重点：" in prompt
        and "本轮定位：反证、取舍与验证" in prompt
        and "最终要回答的问题" in prompt
        and "还没有到最后一轮" in prompt
        and result["case_stage"] == "collecting"
        and result["case_round_role"] == "反证、取舍与验证"
        and result["answer"] == "请按入口拆分曝光和点击，并判断哪个假设最值得先验证。"
        and "【当前分析（待验证）】" in result["detail"]
        and "【可追问的思考问题】" in result["detail"]
        and "已确认：入口转化低" in result.get("case_state", "")
        and "已确认：入口转化低" not in result["detail"]
        and "已确认：入口转化低" not in result["answer"]
        and "【最终判断】" in final_prompt
        and final_result["case_stage"] == "final"
        and final_result["case_round_role"] == "收敛成稿"
        and "核心问题：入口转化低" in final_result["answer"]
        and final_result["detail"] == ""
    )
    print("solver case:", "PASS" if ok else "FAIL")
    return ok


def test_capture_pipeline() -> bool:
    class Shot:
        size = (2, 2)
        bgra = b"\x00" * 16

    class FakeSct:
        def grab(self, region):
            return Shot()

    class FakeOCR:
        def recognize_case(self, image, ratios):
            return {
                "is_valid": True,
                "panels": {
                    "question": "左侧案例\n你需要回答\n核心问题是什么、方向要不要调整、下一步优先做什么",
                    "chat": "第4轮/共5轮\n中间对话",
                    "draft": "右侧草稿",
                },
            }

    class FakeAI:
        def __init__(self):
            self.calls = 0
            self.last_data = {}

        def solve(self, data):
            self.calls += 1
            self.last_data = data
            return {
                "answer": "请按入口拆分曝光、点击和进入。",
                "detail": "【当前分析（待验证）】\n先验证入口。\n\n【还缺的数据】\n1. 入口拆分",
                "source": "DeepSeek",
                "question_type": "case_collab",
                "case_stage": "collecting",
                "case_state": "已确认：入口转化低；仍缺：入口拆分。",
            }

    worker = CaptureThread()
    worker.region = {"left": 0, "top": 0, "width": 2, "height": 2}
    worker.target_hwnd = 0
    worker.sct = FakeSct()
    worker.ocr = FakeOCR()
    worker.ai = FakeAI()
    received = []
    worker.result_signal.connect(lambda item: received.append(item))
    case_memory.clear_state()
    case_memory.save_state(
        "核心问题是什么、方向要不要调整、下一步优先做什么",
        1, 5, "已确认：留存提升；仍缺：场景拆分。"
    )
    worker._process_case_frame()
    worker._process_case_frame()
    saved = case_memory.load_state()
    ok = (
        worker.ai.calls == 1
        and worker.ai.last_data.get("case_round") == 4
        and worker.ai.last_data.get("case_total") == 5
        and len(received) == 2
        and received[0]["question_type"] == "case_collab"
        and received[0]["answer"] == "请按入口拆分曝光、点击和进入。"
        and received[0].get("case_stage") == "collecting"
        and received[0].get("case_round") == 4
        and received[0].get("case_total") == 5
        and received[0].get("case_cached") is False
        and received[1].get("case_cached") is True
        and received[1]["answer"] == "请按入口拆分曝光、点击和进入。"
        and "核心问题是什么" in received[0].get("final_task", "")
        and "核心问题是什么" in worker.ai.last_data.get("final_task", "")
        and "【前几轮插件记忆" in worker.ai.last_data.get("question", "")
        and "已确认：留存提升" in worker.ai.last_data.get("question", "")
        and saved.get("state") == "已确认：入口转化低；仍缺：入口拆分。"
        and saved.get("last_round") == 4
    )
    print("capture pipeline:", "PASS" if ok else "FAIL")
    return ok


def test_overlay_case() -> bool:
    app = QApplication.instance() or QApplication([])
    overlay = AnswerOverlay()
    overlay._do_show_answer({
        "answer": "请按入口拆分，并判断哪个假设最值得先验证。",
        "detail": "【当前分析（待验证）】\n先验证入口。\n\n"
                  "【还缺的数据】\n1. 入口拆分\n\n"
                  "【可追问的思考问题】\n1. 哪个假设最关键？",
        "source": "DeepSeek",
        "question_type": "case_collab",
        "case_stage": "collecting",
        "case_round": 4,
        "case_total": 5,
        "case_round_role": "反证、取舍与验证",
        "final_task": "核心问题是什么、方向要不要调整、下一步优先做什么",
    })
    collecting_ok = (
        "【本轮提问模板】（第4/5轮·反证、取舍与验证）" in overlay.answer_label.text()
        and overlay.task_label.isVisible()
        and "核心问题是什么" in overlay.task_label.text()
        and "【当前分析（待验证）】" in overlay.detail_label.text()
        and "【还缺的数据】" in overlay.detail_label.text()
        and "【可追问的思考问题】" in overlay.detail_label.text()
        and overlay.copy_bar.isVisible()
        and overlay.copy_reply_button.text() == "复制提问模板"
        and overlay.copy_analysis_button.text() == "复制分析/追问"
        and overlay.copy_reply_button.isVisible()
        and overlay.copy_analysis_button.isVisible()
        and overlay._last_reply_text == "请按入口拆分，并判断哪个假设最值得先验证。"
    )
    overlay._do_show_answer({
        "answer": "核心问题：入口转化低；下一步：拆分入口。",
        "detail": "",
        "source": "DeepSeek",
        "question_type": "case_collab",
        "case_stage": "final",
        "case_round": 5,
        "case_total": 5,
        "case_round_role": "收敛成稿",
        "final_task": "核心问题是什么、方向要不要调整、下一步优先做什么",
    })
    final_ok = (
        "【最终判断】（第5/5轮·收敛成稿）" in overlay.answer_label.text()
        and overlay.detail_label.text() == ""
        and overlay.copy_reply_button.text() == "复制最终判断"
        and overlay.copy_analysis_button.isHidden()
        and overlay.task_label.isVisible()
    )
    overlay._do_show_answer({
        "answer": "B",
        "answer_display": "B. 乙",
        "answer_has_content": True,
        "alternative_options": ["C. 丙（1/4次）"],
        "detail": "解析",
        "source": "DeepSeek",
        "question_type": "single_choice",
    })
    content_ok = (
        "B. 乙" in overlay.answer_label.text()
        and overlay.alternatives_label.isVisible()
        and "C. 丙" in overlay.alternatives_label.text()
        and "C. 丙" not in overlay.detail_label.text()
    )
    overlay._do_show_answer({
        "answer": "B",
        "detail": "解析",
        "source": "DeepSeek",
        "question_type": "single_choice",
    })
    normal_ok = (
        not overlay.task_label.isVisible()
        and not overlay.copy_bar.isVisible()
        and overlay.alternatives_label.isHidden()
    )
    ok = collecting_ok and final_ok and content_ok and normal_ok
    print("overlay case:", "PASS" if ok else "FAIL")
    overlay.close()
    return ok


def test_round_parse() -> bool:
    ok = parse_case_round("第4轮/共5轮") == (4, 5)
    ok = ok and parse_case_round("第 5 轮 / 共 5 轮") == (5, 5)
    ok = ok and parse_case_round("no progress here") == (None, None)
    print("round parse:", "PASS" if ok else "FAIL")
    return ok


def test_round_roles() -> bool:
    solver = object.__new__(DeepSeekSolver)
    expected = {
        1: "对齐目标与数据口径",
        2: "拆解关键对象与边界",
        3: "比较方案与竞争解释",
        4: "反证、取舍与验证",
        5: "收敛成稿",
    }
    ok = all(
        solver._case_round_role({"round": round_no, "total": 5}) == role
        for round_no, role in expected.items()
    )
    print("round roles:", "PASS" if ok else "FAIL")
    return ok


def test_state_memory() -> bool:
    case_memory.clear_state()
    task = "整理一版分析给产品负责人：核心问题是什么、功能方向要不要调整。"
    case_memory.save_state(task, 2, 5, "已确认：留存提升；仍缺：场景拆分")
    ok = (
        case_memory.previous_state_for(task, 3)
        == "已确认：留存提升；仍缺：场景拆分"
        and case_memory.previous_state_for(task, 1) == ""
        and case_memory.previous_state_for("另一个任务的最终问题", 3) == ""
        and case_memory.previous_state_for(task, 1) == ""
    )
    case_memory.clear_state()
    print("state memory:", "PASS" if ok else "FAIL")
    return ok


def test_final_review() -> bool:
    solver = object.__new__(DeepSeekSolver)
    solver._call_case_review = lambda prompt: (
        "【最终判断】\n修订后的最终备忘录：明确结论、范围、限制、灰度路径和指标。"
    )
    result = {
        "answer": "初稿：只复述了灰度数据。",
        "detail": "",
        "source": "DeepSeek",
        "question_type": "case_collab",
        "case_stage": "final",
    }
    meta = {
        "round": 5,
        "total": 5,
        "final_task": "是否扩大开放、开放到什么范围、限制哪些场景人群、灰度路径和风险指标？",
        "state": "已确认：留存42%、独立完成率下降。",
    }
    reviewed = solver._review_case_memo(result, meta)
    prompt = solver._build_case_review_prompt(
        meta["final_task"], result["answer"], meta["state"]
    )
    ok = (
        reviewed.get("answer", "").startswith("修订后的最终备忘录")
        and "明确结论" in reviewed.get("answer", "")
        and reviewed.get("final_reviewed") is True
        and reviewed.get("case_stage") == "final"
        and "是否扩大开放" in prompt
        and "可执行指标" in prompt
        and "不要只复述数据" in prompt
    )
    print("final review:", "PASS" if ok else "FAIL")
    return ok


def test_final_review_path() -> bool:
    solver = object.__new__(DeepSeekSolver)
    solver._call_api_with_retry = lambda *args, **kwargs: {
        "answer": "初稿只复述灰度数据。",
        "detail": "",
        "source": "DeepSeek",
        "question_type": "case_collab",
        "case_stage": "final",
    }
    review_calls = []

    def fake_review(result, meta):
        review_calls.append(meta)
        return {
            **result,
            "answer": "复核后的策略备忘录。",
            "final_reviewed": True,
        }

    solver._review_case_memo = fake_review
    result = solver.solve({
        "question": "案例页",
        "options": {},
        "question_type": "case_collab",
        "raw_text": "案例页",
        "is_valid": True,
        "case_round": 5,
        "case_total": 5,
        "final_task": "是否扩大开放、限制哪些场景、灰度路径和指标？",
        "case_state": "已确认：留存提升。",
    })
    ok = (
        len(review_calls) == 1
        and result.get("answer") == "复核后的策略备忘录。"
        and result.get("final_reviewed") is True
        and result.get("case_stage") == "final"
        and review_calls[0].get("final_task", "").startswith("是否扩大开放")
        and review_calls[0].get("state") == "已确认：留存提升。"
    )
    print("final review path:", "PASS" if ok else "FAIL")
    return ok


def test_auto_resume_and_case_guard() -> bool:
    thread = CaptureThread()
    started_paused = thread.paused
    thread.paused = True
    thread.target_hwnd = 123
    thread.case_auto_resume = True
    thread.case_resume_title = "案例页 - 浏览器"
    thread.last_text = "old"
    still_case = thread._maybe_resume_after_case("案例页 - 浏览器")
    resumed = thread._maybe_resume_after_case("AI能力测试题 - 浏览器")
    case_page = looks_like_case_page_text(
        "第1轮/共5轮\n【左侧：题目/案例】\n你需要回答\n某产品策略题\n"
        "【中间：AI协作区对话】\nAI：你好\n【右侧：当前初步观点】\n初步观点"
    )
    normal_question = looks_like_case_page_text(
        "1. 下列哪项属于可再生能源？A. 煤炭 B. 风能 C. 石油 D. 天然气"
    )
    ok = (
        started_paused == (not AUTO_START_SCANNING)
        and still_case is False
        and resumed is True
        and thread.paused is False
        and thread.case_auto_resume is False
        and case_page is True
        and normal_question is False
    )
    print("auto resume/guard:", "PASS" if ok else "FAIL")
    return ok


def test_watermark_cleanup() -> bool:
    engine = object.__new__(OCREngine)
    normal = np.full((200, 300, 3), 255, dtype=np.uint8)
    normal[30:50, 20:280] = 20  # 黑色正文
    watermark = normal.copy()
    watermark[80:180, 20:280] = 170  # 灰色水印
    detected_normal = engine._should_clean_gray_watermark(normal)
    detected_watermark = engine._should_clean_gray_watermark(watermark)
    cleaned = engine._clean_gray_watermark(watermark)
    dark_kept = bool((cleaned[30:50, 20:280] < 80).all())
    gray_removed = bool((cleaned[80:180, 20:280] > 250).all())
    ok = (
        detected_watermark
        and not detected_normal
        and dark_kept
        and gray_removed
    )
    print("watermark cleanup:", "PASS" if ok else "FAIL",
          {"detected_normal": detected_normal,
           "detected_watermark": detected_watermark,
           "dark_kept": dark_kept, "gray_removed": gray_removed})
    return ok


def test_foreground_guard() -> bool:
    if not SCAN_ONLY_WHEN_TARGET_FOREGROUND:
        print("foreground guard: SKIPPED (disabled in config)")
        return True
    thread = CaptureThread()
    thread.target_hwnd = 123
    thread._foreground_skip_logged = False
    with patch("main.get_foreground_window", return_value=456), \
            patch("main.is_own_process_window", return_value=False):
        skipped = thread._target_window_ready() is False
    with patch("main.get_foreground_window", return_value=123):
        ready = thread._target_window_ready() is True
    ok = skipped and ready and thread._foreground_skip_logged is False
    print("foreground guard:", "PASS" if ok else "FAIL")
    return ok


def test_task_extract() -> bool:
    text = (
        "题目背景\n某App 上线新功能。\n"
        "你需要回答\n"
        "整理一版分析给产品负责人：核心问题是什么、功能方向要不要调整、接下来优先做什么。"
    )
    task = extract_case_task(text)
    ok = (
        task.startswith("整理一版分析")
        and "核心问题是什么" in task
        and "功能方向要不要调整" in task
        and "接下来优先做什么" in task
    )
    print("task extract:", "PASS" if ok else "FAIL")
    return ok


def test_web_quiz_ocr_and_prompt() -> bool:
    engine = object.__new__(OCREngine)
    normalized = engine._normalize_lines(
        "（》A. 甲\nQD. 丁\nOA. 乙\n）C. 丙\nC）D. 戊"
    )
    option_lines = engine._normalize_lines("A. 甲\nB. 乙\n（》C. 丙\nQD. 丁")
    options, _ = engine._extract_options_from_lines(option_lines)
    anchor = engine._extract_question_anchor(
        "产品经理进阶笔试\n第1／10题·全套建议35分钟\n"
        "第1套／交易增长与双边市场\n首单转化拆解"
    )
    anchor_next_set = engine._extract_question_anchor(
        "第2套／企业产品\n第7 / 10 题"
    )
    ui_lines = [
        "第1／10题·全套建议35分钟",
        "第1套／交易增长与双边市场",
        "单选·5分",
        "进度保存在当前浏览器。",
        "提交并进入下一题",
        "题型参考Meta产品经理面试指南。案例与数据为模拟。",
        "产品经理进阶笔试",
        "王小明20240101001abc",
        "搜公司/岗位/城市",
        "■答题卡",
        "首页",
        "笔试题库",
        "返回专题",
    ]
    homepage_text = (
        "■答题卡\n返回专题\n中国华能集团笔试·模拟考，已答0/10·09:12\n"
        "搜公司/岗位/城市\n笔试题库\n面试高频题\n首页\n考试题库"
    )
    solver = object.__new__(DeepSeekSolver)
    dependency_note = solver._build_dependency_note(
        "B占用7/1人周，依赖A；C占用5/2人周。",
        {"A": "B和C，共69万元", "B": "A和B，共54万元"},
    )
    parsed = solver._parse_response(
        "解析：\n1. 先扣退款再比较。\n答案：D",
        "single_choice",
        {"A": "甲", "B": "乙", "C": "丙", "D": "丁"},
    )
    ok = (
        normalized[0] == "A. 甲"
        and normalized[1] == "D. 丁"
        and normalized[2] == "A. 乙"
        and normalized[3] == "C. 丙"
        and normalized[4] == "D. 戊"
        and set(options) == {"A", "B", "C", "D"}
        and anchor == "set1|q1"
        and anchor_next_set == "set2|q7"
        and engine._extract_question_anchor(
            "王小明20240101001abc"
        ) == ""
        and engine._extract_question_anchor("3. 某平台的转化率是多少？") == "q3"
        and engine._is_multiple_choice_question(
            "最多选两项，哪种组合三个月净收益最高且可交付？"
        ) is False
        and all(engine._is_ui_noise_line(line) for line in ui_lines)
        and "选项 A" in dependency_note
        and "前置 A" in dependency_note
        and parsed["answer"] == "D"
        and "答案" not in parsed["detail"]
        and engine._is_valid_question(
            homepage_text, {"A": "未答", "B": "已答"}, "single_choice"
        ) is False
        and engine._is_valid_question(homepage_text, {}, "open_ended") is False
        and engine._is_valid_question(
            "请分析一下这个方案的主要风险。", {}, "open_ended"
        ) is True
    )
    print("web quiz OCR/prompt:", "PASS" if ok else "FAIL")
    return ok


def test_sampling_summary() -> bool:
    worker = CaptureThread()
    result = {
        "question_type": "single_choice",
        "options": {"A": "甲", "B": "乙", "C": "丙", "D": "丁"},
    }
    samples = [
        {"answer": "B", "detail": "b1", "source": "DeepSeek"},
        {"answer": "B", "detail": "b2", "source": "DeepSeek"},
        {"answer": "C", "detail": "c1", "source": "DeepSeek"},
        {"answer": "B", "detail": "b3", "source": "DeepSeek"},
    ]
    final = worker._aggregate_samples(samples, result)
    tie = worker._aggregate_samples([samples[0], samples[2]], result)
    content = worker._answer_display({"answer": "B"}, result)
    multi = worker._answer_display({"answer": "A,C"}, result)
    ok = (
        final["answer"] == "B"
        and final["sample_count"] == 4
        and final["sample_votes"] == {"B": 3, "C": 1}
        and final["alternative_labels"] == ["C"]
        and final["alternative_label_counts"] == {"C": 1}
        and tie["answer"] == "B"
        and tie["alternative_labels"] == ["C"]
        and content == "B. 乙"
        and multi == "A. 甲\nC. 丙"
        and worker._answer_has_option_content({"answer": "B"}, result)
        and worker._answer_display({"answer": "B"}, {
            "question_type": "single_choice",
            "options": result["options"],
            "options_auto_labeled": True,
        }) == "第二个选项：乙"
    )
    print("sampling summary:", "PASS" if ok else "FAIL")
    return ok


def _build_sampling_worker(ai):
    class Shot:
        size = (64, 48)
        bgra = b"\x00" * (64 * 48 * 4)

    class FakeSct:
        def grab(self, region):
            return Shot()

    class FakeOCR:
        def recognize(self, image):
            return {
                "is_valid": True,
                "question": "某平台采用新方案后转化率变化的原因是什么？",
                "options": {
                    "A": "甲", "B": "乙", "C": "丙", "D": "丁"
                },
                "question_type": "single_choice",
                "raw_text": "第1套 / 测试卷\n第1／4题\n某平台采用新方案后转化率变化的原因是什么？",
                "question_anchor": "chatgpt-sampling|q1",
            }

    worker = CaptureThread()
    worker.region = {"left": 0, "top": 0, "width": 64, "height": 48}
    worker.target_hwnd = 0
    worker.sct = FakeSct()
    worker.ocr = FakeOCR()
    worker.ai = ai
    return worker


def test_chatgpt_single_answer() -> bool:
    class FakeAI:
        provider_mode = "chatgpt_web_first"

        def __init__(self):
            self.calls = 0

        def solve(self, data, temperature=None):
            self.calls += 1
            return {
                "answer": "B",
                "detail": "解析",
                "source": "ChatGPT网页",
                "question_type": "single_choice",
            }

    old_max = main_module.SAME_QUESTION_MAX_SAMPLES
    main_module.SAME_QUESTION_MAX_SAMPLES = 4
    try:
        ai = FakeAI()
        worker = _build_sampling_worker(ai)
        received = []
        worker.result_signal.connect(lambda item: received.append(item))
        worker._process_frame()
        worker._process_frame()
    finally:
        main_module.SAME_QUESTION_MAX_SAMPLES = old_max
    final = received[-1] if received else {}
    ok = (
        ai.calls == 1
        and len(received) == 1
        and final.get("source") == "ChatGPT网页"
        and final.get("sample_count") == 1
        and final.get("sampling_count") == 1
        and final.get("sampling_max") == 1
        and final.get("sampling_finalized") is True
    )
    print("ChatGPT one answer:", "PASS" if ok else "FAIL")
    return ok


def test_deepseek_web_single_answer() -> bool:
    class FakeAI:
        provider_mode = "chatgpt_web_first"

        def __init__(self):
            self.calls = 0
            self.answers = ["B", "B", "C", "B"]

        def solve(self, data, temperature=None):
            answer = self.answers[self.calls] if self.calls < len(self.answers) else "B"
            self.calls += 1
            return {
                "answer": answer,
                "detail": "解析",
                "source": "DeepSeek",
                "question_type": "single_choice",
            }

    old_max = main_module.SAME_QUESTION_MAX_SAMPLES
    main_module.SAME_QUESTION_MAX_SAMPLES = 4
    try:
        ai = FakeAI()
        worker = _build_sampling_worker(ai)
        received = []
        worker.result_signal.connect(lambda item: received.append(item))
        worker._process_frame()
        worker._process_frame()
    finally:
        main_module.SAME_QUESTION_MAX_SAMPLES = old_max
    final = received[-1] if received else {}
    ok = (
        ai.calls == 1
        and len(received) == 1
        and final.get("source") == "DeepSeek"
        and final.get("sample_count") == 1
        and final.get("sampling_max") == 1
        and final.get("sampling_finalized") is True
    )
    print("DeepSeek web one answer:", "PASS" if ok else "FAIL")
    return ok


def test_ocr_identity_dedupes_same_question() -> bool:
    class Shot:
        size = (64, 48)

        def __init__(self, fill: int):
            self.bgra = bytes([fill]) * (64 * 48 * 4)

    class FakeSct:
        def __init__(self):
            self.calls = 0

        def grab(self, region):
            self.calls += 1
            # 前两帧是同一道题、画面相同；第三帧是另一道题，画面也不同。
            return Shot(0 if self.calls <= 2 else 255)

    class StaleAnchorOCR:
        def __init__(self):
            self.calls = 0

        def recognize(self, image):
            self.calls += 1
            if self.calls in (1, 2):
                # 同一道题的第一帧与第二帧；第二帧 OCR 把题号误读成 q2。
                return {
                    "is_valid": True,
                    "question": "会计核算的基本前提是什么？",
                    "options": {
                        "A": "会计主体", "B": "货币计量",
                        "C": "持续经营", "D": "权责发生制",
                    },
                    "question_type": "single_choice",
                    "raw_text": "第1套\n第1题\n会计核算的基本前提是什么？",
                    "question_anchor": "set1|q1" if self.calls == 1 else "set1|q2",
                }
            # 同一题号锚点，但 OCR 内容已经变成另一道题。
            return {
                "is_valid": True,
                "question": "下列哪项属于可再生能源？",
                "options": {
                    "A": "煤炭", "B": "风能", "C": "石油", "D": "天然气",
                },
                "question_type": "single_choice",
                "raw_text": "第1套\n第2题\n下列哪项属于可再生能源？",
                "question_anchor": "set1|q2",
            }

    class FakeAI:
        provider_mode = "chatgpt_web_first"

        def __init__(self):
            self.calls = 0

        def solve(self, data, temperature=None):
            self.calls += 1
            return {
                "answer": "B",
                "detail": "解析",
                "source": "ChatGPT网页",
                "question_type": "single_choice",
            }

    worker = CaptureThread()
    worker.region = {"left": 0, "top": 0, "width": 64, "height": 48}
    worker.target_hwnd = 0
    worker.sct = FakeSct()
    worker.ocr = StaleAnchorOCR()
    worker.ai = FakeAI()
    received = []
    worker.result_signal.connect(lambda item: received.append(item))
    for _ in range(3):
        worker._process_frame()
    ok = (
        worker.ai.calls == 2
        and len(received) == 2
        and received[0].get("question") == "会计核算的基本前提是什么？"
        and received[1].get("question") == "下列哪项属于可再生能源？"
    )
    print("OCR identity dedupe:", "PASS" if ok else "FAIL")
    return ok


def main() -> int:
    results = [
        test_ocr_panels(),
        test_solver_case_output(),
        test_capture_pipeline(),
        test_overlay_case(),
        test_round_parse(),
        test_round_roles(),
        test_state_memory(),
        test_final_review(),
        test_final_review_path(),
        test_auto_resume_and_case_guard(),
        test_watermark_cleanup(),
        test_foreground_guard(),
        test_task_extract(),
        test_web_quiz_ocr_and_prompt(),
        test_sampling_summary(),
        test_chatgpt_single_answer(),
        test_deepseek_web_single_answer(),
        test_ocr_identity_dedupes_same_question(),
    ]
    print("ALL PASS" if all(results) else "SOME CHECKS FAILED")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
