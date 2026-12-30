"""
AI解题模块 - 使用 ChatGPT网页 / DeepSeek网页进行答案推理
改进：支持主备切换、重试机制、更完善的错误处理、更健壮的解析
"""

import os
import re
import time
import logging
from typing import Dict, Optional

from option_labels import cn_to_number, format_options_for_prompt
from config import CASE_FINAL_REVIEW
from llm_providers import (
    AI_ANSWER_SOURCES,
    MODE_CHATGPT_WEB_FIRST,
    MODE_CHATGPT_WEB_ONLY,
    MODE_DEEPSEEK,
    SOURCE_DEEPSEEK,
    build_provider_router,
    normalize_provider_mode,
    provider_mode_label,
)

logger = logging.getLogger(__name__)


class DeepSeekSolver:
    """答案推理器：本地知识库 + ChatGPT网页 / DeepSeek网页主备调度。"""

    MAX_RETRIES = 3
    RETRY_DELAY = 1
    TIMEOUT = 15
    SUBJECTIVE_MAX_CHARS = 300
    OBJECTIVE_MAX_TOKENS = 450
    SUBJECTIVE_MAX_TOKENS = 1000
    CASE_MAX_CHARS = 20000
    CASE_MAX_TOKENS = 2000
    CASE_REVIEW_MAX_TOKENS = 2500

    def __init__(
        self,
        provider_mode: str = MODE_CHATGPT_WEB_ONLY,
        chatgpt_web_client=None,
        deepseek_web_client=None,
        provider_failure_cooldown: float = 60.0,
    ):
        self.provider_mode = normalize_provider_mode(provider_mode)

        # 预先导入本地知识库（避免每次调用时动态导入）
        try:
            from config import LOCAL_KNOWLEDGE
            self.local_knowledge = LOCAL_KNOWLEDGE
        except ImportError:
            logger.warning("无法导入本地知识库，将跳过本地查询")
            self.local_knowledge = {}

        if (
            self.provider_mode in (MODE_CHATGPT_WEB_ONLY, MODE_CHATGPT_WEB_FIRST)
            and chatgpt_web_client is None
        ):
            from config import (
                CHATGPT_WEB_CDP_TIMEOUT,
                CHATGPT_WEB_CDP_URL,
                CHATGPT_WEB_CHAT_URL,
                CHATGPT_WEB_CONVERSATION_URL,
                CHATGPT_WEB_NEW_CHAT,
                CHATGPT_WEB_TIMEOUT,
            )
            from chatgpt_web import ChatGPTWebClient

            chatgpt_web_client = ChatGPTWebClient(
                cdp_url=CHATGPT_WEB_CDP_URL,
                chat_url=CHATGPT_WEB_CHAT_URL,
                timeout=CHATGPT_WEB_TIMEOUT,
                new_chat_per_session=CHATGPT_WEB_NEW_CHAT,
                target_conversation_url=CHATGPT_WEB_CONVERSATION_URL,
                cdp_timeout=CHATGPT_WEB_CDP_TIMEOUT,
            )

        if (
            deepseek_web_client is None
            and self.provider_mode in (MODE_CHATGPT_WEB_FIRST, MODE_DEEPSEEK)
        ):
            from config import (
                CHATGPT_WEB_CDP_TIMEOUT,
                CHATGPT_WEB_CDP_URL,
                DEEPSEEK_WEB_CHAT_URL,
                DEEPSEEK_WEB_NEW_CHAT,
                DEEPSEEK_WEB_TIMEOUT,
            )
            from deepseek_web import DeepSeekWebClient

            deepseek_web_client = DeepSeekWebClient(
                cdp_url=CHATGPT_WEB_CDP_URL,
                chat_url=DEEPSEEK_WEB_CHAT_URL,
                timeout=DEEPSEEK_WEB_TIMEOUT,
                new_chat_per_session=DEEPSEEK_WEB_NEW_CHAT,
                cdp_timeout=CHATGPT_WEB_CDP_TIMEOUT,
            )

        self.router = build_provider_router(
            self.provider_mode,
            deepseek_web_client=deepseek_web_client,
            chatgpt_web_client=chatgpt_web_client,
            failure_cooldown=provider_failure_cooldown,
        )

        logger.info(
            "AI解题器初始化完成，模式: %s",
            provider_mode_label(self.provider_mode),
        )

    @classmethod
    def from_config(cls, config: Dict):
        """从配置字典创建实例"""
        mode = normalize_provider_mode(
            config.get("AI_PROVIDER_MODE", MODE_CHATGPT_WEB_ONLY)
        )
        chatgpt_web_client = None
        if mode in (MODE_CHATGPT_WEB_ONLY, MODE_CHATGPT_WEB_FIRST):
            from chatgpt_web import ChatGPTWebClient

            chatgpt_web_client = ChatGPTWebClient(
                cdp_url=config.get(
                    "CHATGPT_WEB_CDP_URL", "http://127.0.0.1:9222"
                ),
                chat_url=config.get(
                    "CHATGPT_WEB_CHAT_URL", "https://chatgpt.com/"
                ),
                timeout=config.get("CHATGPT_WEB_TIMEOUT", 120.0),
                new_chat_per_session=config.get(
                    "CHATGPT_WEB_NEW_CHAT", True
                ),
                target_conversation_url=config.get(
                    "CHATGPT_WEB_CONVERSATION_URL", ""
                ),
                cdp_timeout=config.get("CHATGPT_WEB_CDP_TIMEOUT", 3.0),
            )
        deepseek_web_client = None
        if mode in (MODE_CHATGPT_WEB_FIRST, MODE_DEEPSEEK):
            from deepseek_web import DeepSeekWebClient

            deepseek_web_client = DeepSeekWebClient(
                cdp_url=config.get(
                    "CHATGPT_WEB_CDP_URL", "http://127.0.0.1:9222"
                ),
                chat_url=config.get(
                    "DEEPSEEK_WEB_CHAT_URL", "https://chat.deepseek.com/"
                ),
                timeout=config.get("DEEPSEEK_WEB_TIMEOUT", 120.0),
                new_chat_per_session=config.get("DEEPSEEK_WEB_NEW_CHAT", True),
                cdp_timeout=config.get("CHATGPT_WEB_CDP_TIMEOUT", 3.0),
            )
        return cls(
            provider_mode=mode,
            chatgpt_web_client=chatgpt_web_client,
            deepseek_web_client=deepseek_web_client,
            provider_failure_cooldown=config.get(
                "CHATGPT_WEB_RETRY_COOLDOWN", 60.0
            ),
        )

    def solve(self, question_data: Dict, temperature: Optional[float] = None) -> Dict:
        """解题主入口；temperature 可用于同一道题的多次采样。"""
        if not question_data or not question_data.get('is_valid'):
            return {
                "answer": "?",
                "detail": "未识别题目",
                "source": "error"
            }

        question = question_data['question']
        options = question_data.get('options', {})
        question_type = question_data.get('question_type', 'choice')
        raw_text = question_data.get('raw_text', '')
        options_auto_labeled = bool(question_data.get('options_auto_labeled'))
        case_meta = None
        if question_type == "case_collab":
            case_meta = {
                "round": question_data.get("case_round"),
                "total": question_data.get("case_total"),
                "final_task": question_data.get("final_task", ""),
                "state": question_data.get("case_state", ""),
            }

        if not question:
            return {
                "answer": "?",
                "detail": "题目为空",
                "source": "error"
            }

        logger.debug(f"开始解题: {question[:50]}...")

        # 第1步：查本地知识库（案例分析页不使用本地题库）
        t0 = time.time()
        local_result = (
            None if question_type == "case_collab"
            else self._check_local(question)
        )
        t1 = time.time()
        if local_result:
            logger.info(f"⏱ AI本地库命中: {t1-t0:.3f}s")
            logger.debug("命中本地知识库")
            return {
                **local_result,
                "source": "本地库",
                "question_type": question_type,
            }

        # 第2步：调用 AI（DeepSeek 用完整 OCR 文本；ChatGPT 普通题优先只上传截图）
        image_path = None
        image_prompt = None
        if question_type != "case_collab":
            candidate = (
                question_data.get("screenshot_path")
                or question_data.get("image_path")
            )
            if candidate:
                if os.path.isfile(candidate):
                    image_path = candidate
                    try:
                        batch_index = max(
                            1, int(question_data.get("screenshot_index") or 1)
                        )
                        batch_total = max(
                            1, int(question_data.get("screenshot_total") or 1)
                        )
                    except (TypeError, ValueError):
                        batch_index = batch_total = 1
                    batch_index = min(batch_index, batch_total)
                    image_prompt = self._build_image_prompt(
                        question_type, options_auto_labeled,
                        batch_index, batch_total,
                    )
                else:
                    logger.warning(
                        "截图文件不存在，ChatGPT 将退回 OCR 文本：%s",
                        candidate,
                    )
        question_for_api = question
        dependency_note = self._build_dependency_note(question, options)
        if dependency_note:
            question_for_api += "\n\n【程序依赖预检】\n" + dependency_note
            logger.info("检测到选项违反依赖约束，已附加预检提示")
        api_result = self._call_api_with_retry(
            question_for_api, options, question_type, raw_text,
            options_auto_labeled, case_meta, temperature,
            image_path=image_path, image_prompt=image_prompt,
        )
        t2 = time.time()
        logger.info(f"⏱ AI本地库:{t1-t0:.3f}s 网页AI+重试:{t2-t1:.2f}s")
        if (
            question_type == "case_collab"
            and self._case_is_final(case_meta)
            and api_result.get("source") in AI_ANSWER_SOURCES
        ):
            api_result = self._review_case_memo(api_result, case_meta)
        if question_type == "case_collab":
            api_result.setdefault("case_stage", self._case_stage(case_meta))
            api_result.setdefault(
                "case_round_role", self._case_round_role(case_meta)
            )
        api_result.setdefault("question_type", question_type)
        return api_result

    def solve_screenshot(self, image_path: str) -> Dict:
        """直接把一张原图交给网页 AI；本地不做 OCR、不解析题目、不去重。"""
        if not image_path or not os.path.isfile(image_path):
            return {
                "answer": "?",
                "detail": "截图文件不存在",
                "source": "error",
                "question_type": "screenshot",
            }
        system_prompt = (
            "你是答题助手。请直接根据用户上传的题目截图作答，自行判断题型。"
            "单选题只写一个选项标记；多选题写全部正确选项标记并用逗号分隔；"
            "判断题写“正确”或“错误”；填空题写应填内容；"
            "开放题分点作答。解析用编号分点说明理由，最后给答案。"
            "不要复述题目，不要描述截图，不要回答或重复对话历史里的旧题目。"
            "如果选项没有 A/B/C/D 标签，答案和解析中使用“第一个选项”等中文序号。"
        )
        image_prompt = (
            "请只看本条消息中新上传的截图，回答截图中的题目。"
            "不要回答或重复对话历史里的旧题目和旧答案；不要复述题目，不要描述截图。"
            "请先判断题型，再严格按下面的格式输出（解析在前、答案最后）：\n"
            "解析：\n"
            "1. <理由/依据>\n"
            "2. <理由/依据>\n"
            "3. <理由/依据>\n"
            "答案：..."
        )
        try:
            completion = self.router.complete(
                system_prompt=system_prompt,
                user_prompt="",
                temperature=0.0,
                max_tokens=self.OBJECTIVE_MAX_TOKENS,
                timeout=self.TIMEOUT,
                image_path=image_path,
                image_prompt=image_prompt,
            )
            content = str(completion.text or "").strip()
            if not content:
                return {
                    "answer": "?",
                    "detail": "网页 AI 返回空响应",
                    "source": "error",
                    "question_type": "screenshot",
                }
            parsed = self._parse_response(
                content, "screenshot", {}, False, source=completion.source
            )
            if parsed.get("answer") in ("?", "", None):
                parsed["answer"] = content[:2000]
            parsed["question_type"] = "screenshot"
            return parsed
        except Exception as exc:  # pylint: disable=broad-except
            fatal = bool(getattr(exc, "no_retry", False))
            logger.error("截图直传网页 AI 失败: %s", exc)
            return {
                "answer": "?",
                "detail": f"网页AI失败: {str(exc)[:30]}",
                "source": "error",
                "fatal": fatal,
                "question_type": "screenshot",
            }

    def _build_image_prompt(
        self, question_type: str, options_auto_labeled: bool,
        batch_index: int = 1, batch_total: int = 1,
    ) -> str:
        """ChatGPT 图片模式的用户提示：只给格式要求，不包含 OCR 题目文字。"""
        if batch_total > 1:
            locator = (
                f"截图里按从上到下的顺序有多道题，请只回答第 {batch_index} 道题，"
                "不要回答其他题目。"
            )
        else:
            locator = "请回答我上传的截图中的题目。"
        instruction = (
            locator
            + " 请只看本条消息中新上传的截图，不要回答或重复对话历史里的旧题目和旧答案。"
            + " 请直接查看截图中的题目和选项，不要复述题目，不要描述截图。"
        )
        return self._build_prompt(
            instruction, "", question_type, "", options_auto_labeled, None
        )

    def _check_local(self, question_text: str) -> Optional[Dict]:
        """在本地知识库中查找匹配"""
        if not self.local_knowledge:
            return None

        for item_key, item_data in self.local_knowledge.items():
            keys = item_data.get('keys', [])
            matched_count = sum(1 for key in keys if key in question_text)
            if matched_count >= 1:
                logger.debug(f"本地库匹配: {item_key} ({matched_count}/{len(keys)} 关键词)")
                return {
                    "answer": item_data.get('answer', '?'),
                    "detail": item_data.get('detail', '')
                }
        return None

    def _call_api_with_retry(
        self, question: str, options: Dict, question_type: str, raw_text: str,
        options_auto_labeled: bool = False,
        case_meta: Optional[Dict] = None,
        temperature: Optional[float] = None,
        image_path: Optional[str] = None,
        image_prompt: Optional[str] = None,
    ) -> Dict:
        """调用当前网页 AI 提供方，带重试机制"""
        last_error = None
        fatal = False

        for attempt in range(self.MAX_RETRIES):
            try:
                t0 = time.time()
                result = self._call_api(
                    question, options, question_type, raw_text,
                    options_auto_labeled, case_meta, temperature,
                    image_path=image_path, image_prompt=image_prompt,
                )
                t1 = time.time()
                logger.info(f"⏱ AI单次调用: {t1-t0:.2f}s (尝试{attempt+1}/{self.MAX_RETRIES})")
                if result.get('source') != 'api_error':
                    return result
                last_error = result.get('detail', '未知错误')
            except Exception as e:  # pylint: disable=broad-except
                last_error = str(e)
                if getattr(e, "no_retry", False):
                    fatal = True
                    logger.error(
                        "检测到消息可能已发送但状态未确认，停止自动重试: %s",
                        e,
                    )
                    break
                logger.warning(f"AI调用失败 (尝试 {attempt + 1}/{self.MAX_RETRIES}): {e}")

            if attempt < self.MAX_RETRIES - 1:
                wait_time = self.RETRY_DELAY * (attempt + 1)
                logger.debug(f"等待 {wait_time} 秒后重试...")
                time.sleep(wait_time)

        logger.error(f"网页 AI 调用全部失败: {last_error}")
        return {
            "answer": "?",
            "detail": f"网页AI失败: {last_error[:30]}",
            "source": "error",
            "fatal": fatal,
        }

    def _call_api(
        self, question: str, options: Dict, question_type: str, raw_text: str,
        options_auto_labeled: bool = False,
        case_meta: Optional[Dict] = None,
        temperature: Optional[float] = None,
        image_path: Optional[str] = None,
        image_prompt: Optional[str] = None,
    ) -> Dict:
        """调用当前主选/备选 AI 提供方获取答案"""
        options_text = self._format_options(options, options_auto_labeled)
        prompt = self._build_prompt(
            question, options_text, question_type, raw_text,
            options_auto_labeled, case_meta
        )

        try:
            logger.debug(
                "调用AI，问题长度: %d，题型: %s，模式: %s，图片: %s",
                len(question), question_type, self.provider_mode,
                bool(image_path),
            )

            if question_type == "case_collab":
                system_content = (
                    "你是产品案例分析与AI协作助手。请严格按照用户消息中这一轮要求的格式输出。"
                    "未到最后一轮时不要下最终结论；最后一轮才输出完整判断。"
                )
                max_tokens = self.CASE_MAX_TOKENS
            elif question_type == "open_ended":
                system_content = (
                    "你是学习辅助答疑助手。请严格按照用户消息中要求的格式输出："
                    "先分点作答，再另起一行以“解析：”开头，用编号分点说明依据。"
                )
                max_tokens = self.SUBJECTIVE_MAX_TOKENS
            else:
                system_content = (
                    "你是答题助手。请严格按照用户消息中要求的格式输出。"
                    "单选题只写一个选项标记；多选题写全部正确选项标记并用逗号分隔；"
                    "判断题写“正确”或“错误”；填空题写应填内容；"
                    "解析用编号分点说明理由。"
                )
                if options_auto_labeled:
                    system_content += (
                        "本题选项没有 A/B/C/D 标签，请用“第一个选项”等中文序号"
                        "指代选项，不要使用 A、B、C、D。"
                    )
                max_tokens = self.OBJECTIVE_MAX_TOKENS

            completion = self.router.complete(
                system_prompt=system_content,
                user_prompt=prompt,
                temperature=0.0 if temperature is None else temperature,
                max_tokens=max_tokens,
                timeout=self.TIMEOUT,
                image_path=image_path,
                image_prompt=image_prompt,
            )
            content = completion.text.strip()
            logger.debug("AI响应（%s）: %s", completion.source, content[:100])

            result = self._parse_response(
                content, question_type, options, options_auto_labeled,
                case_meta, source=completion.source
            )

            return result

        except Exception as e:
            logger.error(f"AI调用异常: {e}")
            raise

    def _format_options(
        self, options: Dict, auto_labeled: bool = False
    ) -> str:
        return format_options_for_prompt(options, auto_labeled)

    @staticmethod
    def _case_round_info(case_meta: Optional[Dict]):
        if not case_meta:
            return None, None
        try:
            current = int(case_meta.get("round"))
            total = int(case_meta.get("total"))
        except (TypeError, ValueError):
            return None, None
        if current <= 0 or total <= 0:
            return None, None
        return current, total

    def _case_is_final(self, case_meta: Optional[Dict]) -> bool:
        current, total = self._case_round_info(case_meta)
        return bool(current and total and current >= total)

    def _case_stage(self, case_meta: Optional[Dict]) -> str:
        return "final" if self._case_is_final(case_meta) else "collecting"

    def _case_round_role(self, case_meta: Optional[Dict]) -> str:
        """当前轮在五步提问架构中的定位。"""
        current, total = self._case_round_info(case_meta)
        if not current or not total:
            return "补充证据与验证"
        if current >= total:
            return "收敛成稿"
        if current == 1:
            return "对齐目标与数据口径"
        if current == 2 and total >= 4:
            return "拆解关键对象与边界"
        if current == total - 2:
            return "比较方案与竞争解释"
        if current == total - 1:
            return "反证、取舍与验证"
        return "补充证据与验证"

    def _build_case_review_prompt(
        self, final_task: str, memo: str, state: str = ""
    ) -> str:
        state_block = state.strip() or "（无）"
        return f"""你是严格的产品评审会评委，负责审查并完善待提交的最终备忘录。

最终任务：
{final_task}

前几轮已确认的数据/决策/状态（仅供参考，可能不完整）：
{state_block}

待审查的最终备忘录：
{memo}

请逐项检查以下要求：
0. 如果草案主要是复述数据、没有给出实质策略，必须重写；不要只复述数据；
1. 是否逐项回答了最终任务里的每个小问，尤其是“是否/什么范围/哪些限制/如何设计路径与指标/取舍依据”等要求；
2. 是否给出了明确的结论和有条件的策略，而不是只复述数据、只说“适度开放”、或把问题原样重复一遍；
3. 是否给出了开放/执行范围：比例、人群分层、场景或使用频次等适用对象；
4. 是否明确需要限制的人群、场景、功能及默认模式，包含必要的使用上限或控制措施；
5. 是否给出了分阶段的灰度路径、每阶段对象/比例、观察周期、进入下一阶段和停止/回滚条件；
6. 是否给出了可执行指标及其口径/阈值，而不只是列出指标名称；
7. 是否体现了取舍依据、未验证假设、数据局限和风险/止损信号；
8. 是否避免编造数据，未验证的数据是否明确标注为假设/待验证。
如果最终任务本身只是分析题而不是策略题，不要硬套策略结构，但仍不得只复述数据。

如果备忘录已经满足要求，请原样输出备忘录正文（可做必要的文字润色）。
如果有缺项，请直接重写一份完整的最终备忘录，保留原有正确数据、判断和结论，补齐缺项；不要只输出“缺少某某”的点评。
篇幅控制在约1200字以内，优先写可执行的结论、边界、规则、路径和指标，不要展开背景铺垫。
只输出最终备忘录正文，不要输出检查过程、说明文字或“【最终判断】”标题。
不要引入草稿和状态记忆中没有的新数据；缺少的数据请标注为假设/待验证。"""

    def _call_case_review(self, prompt: str) -> str:
        last_error = None
        for attempt in range(2):
            try:
                completion = self.router.complete(
                    system_prompt=(
                        "你是严格的产品评审会评委。直接返回最终备忘录正文，"
                        "不要输出检查过程或额外说明。"
                    ),
                    user_prompt=prompt,
                    temperature=0.0,
                    max_tokens=self.CASE_REVIEW_MAX_TOKENS,
                    timeout=self.TIMEOUT,
                )
                content = completion.text.strip()
                if content:
                    return content
            except Exception as e:  # pylint: disable=broad-except
                last_error = e
                logger.warning(
                    "案例最终复核失败（第%d次）: %s", attempt + 1, e
                )
        if last_error:
            logger.warning("案例最终复核最终失败，保留初稿: %s", last_error)
        return ""

    def _review_case_memo(
        self, result: Dict, case_meta: Optional[Dict]
    ) -> Dict:
        if not CASE_FINAL_REVIEW:
            return result
        final_task = str((case_meta or {}).get("final_task") or "").strip()
        memo = str(result.get("answer") or "").strip()
        if not final_task or not memo or memo == "?":
            return result
        state = str((case_meta or {}).get("state") or "").strip()
        prompt = self._build_case_review_prompt(final_task, memo, state)
        reviewed = self._call_case_review(prompt)
        if not reviewed:
            return result
        reviewed = re.sub(
            r'^\s*(?:#{1,3}\s*)?【?\s*最终判断\s*】?\s*[:：]?\s*',
            "", reviewed
        ).strip()
        if not reviewed:
            return result
        revised = dict(result)
        revised["answer"] = reviewed[:8000]
        revised["final_reviewed"] = True
        logger.info("案例最终备忘录已二次复核/修订 (%d字)", len(reviewed))
        return revised

    @staticmethod
    def _build_dependency_note(question: str, options: Dict[str, str]) -> str:
        """找出明显违反“X 依赖 Y”的选项组合，供模型优先排除。

        例如题干写“B 依赖 A”，选项文本是“B 和 C”，则 B 的前置 A
        没有同时出现，这个选项不可交付。
        """
        if not options:
            return ""
        dependencies = []
        for match in re.finditer(
            r'(?<![A-Za-z])([A-Z])[^。；\n]{0,30}?(?:依赖|需要)\s*([A-Z])(?![A-Za-z])',
            question or '',
        ):
            dependent, prerequisite = match.group(1), match.group(2)
            if dependent != prerequisite and (
                dependent, prerequisite
            ) not in dependencies:
                dependencies.append((dependent, prerequisite))
        if not dependencies:
            return ""
        notes = []
        for label, option_text in options.items():
            selected = set(re.findall(
                r'(?<![A-Za-z])([A-Z])(?![A-Za-z])', option_text or ''
            ))
            if not selected:
                continue
            for dependent, prerequisite in dependencies:
                if dependent in selected and prerequisite not in selected:
                    notes.append(
                        f"选项 {label} 的文本“{(option_text or '')[:40]}”"
                        f"包含 {dependent}，但没有同时包含其前置 {prerequisite}，"
                        "按题干依赖关系不可交付，不能选。"
                    )
        if not notes:
            return ""
        return "\n".join(notes) + "\n请先排除以上选项，再在剩余可行选项中比较。"

    def _build_prompt(
        self, question: str, options_text: str, question_type: str, raw_text: str,
        options_auto_labeled: bool = False,
        case_meta: Optional[Dict] = None
    ) -> str:
        if question_type == "case_collab":
            current, total = self._case_round_info(case_meta)
            final_round = self._case_is_final(case_meta)
            role = self._case_round_role(case_meta)
            if current and total:
                round_text = (
                    f"当前进度：第{current}轮/共{total}轮"
                    f"（{'最后一轮' if final_round else '还没有到最后一轮'}）。"
                    f"本轮定位：{role}。"
                )
            else:
                round_text = (
                    "当前轮次未识别：在不能确认是最后一轮时，先按还没到最后一轮处理。"
                    f"本轮先按“{role}”处理。"
                )
            architecture_text = (
                "整体提问架构：对齐目标与数据口径 → 拆解关键对象与边界 → "
                "比较方案与竞争解释 → 反证、取舍与验证 → 收敛成稿。"
                "请只推进本轮定位对应的任务，不要提前跳到后面的阶段。"
            )
            role_guidance = {
                "对齐目标与数据口径": (
                    "先明确最终交付、收益/风险指标分类和数据地图；"
                    "不要把未确认的某种分层当成一定存在，先问可用数据、口径、样本量。"
                ),
                "拆解关键对象与边界": (
                    "用已经确认的数据拆分人群、场景或请求类型，指出收益与风险边界；"
                    "对已经确认没有的数据，不要反复索要。"
                ),
                "比较方案与竞争解释": (
                    "基于拆分设计并比较限制/方案，明确功能限制、默认模式和取舍依据；"
                    "不要停留在继续要数据。"
                ),
                "反证、取舍与验证": (
                    "把方案落成可执行的灰度/实施路径、阶段对象与比例、"
                    "进入退出与停止回滚条件、指标阈值。"
                ),
                "收敛成稿": "最后只写最终策略/判断，逐项回答最终任务。",
            }.get(role, "只推进当前轮的任务，不要提前跳到后面的阶段。")

            if final_round:
                return f"""{round_text}
{architecture_text}
本轮重点：{role_guidance}
这是一个“案例背景 + AI协作对话”的产品分析任务页面。
下面是页面识别出的最终任务与三栏文字（左：题目与数据；中：AI协作区对话；右：当前初步观点草稿）：

{question[:self.CASE_MAX_CHARS]}

当前是最后一轮，问答区即将关闭。请不要再向AI提问，直接输出完整判断。
必须先抓住页面顶部的【最终要回答的问题】/左侧“你需要回答”要求，最终判断必须逐项覆盖它的每个小问，不能漏项、不能跑题。
如果页面中有【前几轮插件记忆】，请参考其中已确认的事实和已确定的决策；当前页面新出现的数据/对话优先于旧记忆。
请严格只输出以下一个部分：

【最终判断】
完整回答页面顶部的【最终要回答的问题】/左侧“你需要回答”的全部小问，不要漏项；如果任务原话和下面的建议结构不一致，以任务原话为准。建议按以下顺序：
1. 核心问题/结论（先用一两句话给判断，用页面数据和已有对话支撑）；
2. 关键证据与数据依据（哪些事实支持，哪些只是推断）；
3. 功能方向判断（要不要调整，为什么）；
4. 接下来的优先动作（先做什么、为什么）；
5. 风险、待验证项和对当前初步观点草稿的确认或修正。
要求：具体、分点或短段落，控制在800字以内；不要编造页面没有的数据，没拿到的数据要说明其不确定性。

不要输出【本轮提问模板】【当前分析（待验证）】【还缺的数据】【可追问的思考问题】。
注意：忽略倒计时、按钮、输入框提示等界面元素；右侧“预览”与上面草稿重复时，以草稿为准。"""

            return f"""{round_text}
{architecture_text}
本轮重点：{role_guidance}
这是一个“案例背景 + AI协作对话”的产品分析任务页面。
下面是页面识别出的最终任务与三栏文字（左：题目与数据；中：AI协作区对话；右：当前初步观点草稿）：

{question[:self.CASE_MAX_CHARS]}

当前还不是最后一轮，请只输出以下四个部分，不要下最终结论。
所有分析、数据请求、思考问题和提问模板都必须服务于页面顶部的【最终要回答的问题】/左侧“你需要回答”，不要脱离最终任务。
如果页面中有【前几轮插件记忆】，请结合它更新；当前页面新出现的数据/对话优先于旧记忆。

【当前分析（待验证）】
用2~3条说明：现在可以确认什么、有哪些可能假设、还缺少什么导致不能下结论。用“可能/待验证”的语气。

【还缺的数据】
用2~4条列出最值得向AI追问的数据：指标、拆分维度（如入口/官方话题/用户自建/7日留存口径等）、统计口径，以及为什么需要它。

【可追问的思考问题】
针对当前对话和草稿，提出2~3个不只是要数据、而是能推动思考的问题。例如：当前最关键的假设是什么、什么结果会证伪它、两个竞争解释如何区分、现有证据能支持到什么程度、初步观点中哪一步推理最薄弱、如果只能采取一个动作怎么定取舍。要结合当前页面，不要泛泛而问。

【本轮提问模板】
给一段可以直接发到中间“AI协作区”的话（100~260字），按下面四段自然融入，不要写小标题：
① 我想验证/判断什么（对应本轮定位和最终任务）；
② 已知的一两个关键事实（用数字或当前判断）；
③ 请AI补的数据/拆分/口径（如果本轮没有数据缺口，可以省略或改成确认口径）；
④ 请AI做的判断、反证或取舍（什么结果会支持/推翻假设、下一步优先验证什么）。
要具体、自然，一次只推进一个决策点，不要用“最终结论”的口吻。

【状态记忆】
写给下一轮插件记忆使用（不会展示给用户），不超过5行：
已确认的事实/数据口径；当前假设；已经确定的决策、边界或规则；仍缺的数据；下一轮优先做什么。不要重复本轮模板全文。

输出顺序固定为：当前分析 → 还缺的数据 → 可追问的思考问题 → 本轮提问模板 → 状态记忆。不要输出【最终判断】，不要提前给出完整结论。
注意：忽略倒计时、按钮、输入框提示等界面元素；右侧“预览”与上面草稿重复时，以草稿为准。"""

        if question_type == "open_ended":
            return f"""题型：主观题/开放题
题目：{question}

OCR原文：
{raw_text[:800]}

要求：
1. 先分点（1. 2. 3.）给出作答内容，列出关键要点；作答总字数控制在 {self.SUBJECTIVE_MAX_CHARS} 字以内。
2. 再另起一行，以“解析：”开头，用编号分点（1. 2. 3.）说明依据或思路，每点一句话，最多 3 点。
3. 严格按下面的格式输出，不要输出其他多余内容：
答案：
<分点作答内容>
解析：
1. <依据/思路>
2. <依据/思路>"""

        answer_rule = {
            "single_choice": "这是单选题，请只输出一个最合适的选项标记，例如 A。",
            "multiple_choice": "这是多选题，请输出所有正确选项标记，用英文逗号分隔，例如 A,C。",
            "choice": "这是选择题，请输出最可能的选项标记，例如 A 或 A,C。",
            "true_false": "这是判断题，请只输出“正确”或“错误”。",
            "fill_blank": "这是填空题，请直接输出应填内容；如果有多个空，用分号分隔。",
            "open_ended": "这不是标准选择题，请输出分点作答内容。",
        }.get(question_type, "请输出分点作答内容。")

        if options_auto_labeled and question_type in (
            "single_choice", "multiple_choice", "choice"
        ):
            if question_type == "multiple_choice":
                answer_rule = (
                    "这是多选题，选项没有 A/B/C/D 标签。请使用“第一个选项、"
                    "第三个选项”这种表述输出所有正确选项；不要使用 A、B、C、D。"
                )
            else:
                answer_rule = (
                    "这是单选题，选项没有 A/B/C/D 标签。请使用“第三个选项”"
                    "这种表述输出答案；不要使用 A、B、C、D。"
                )
        elif options_auto_labeled and question_type == "true_false":
            answer_rule = (
                "这是判断题，请只输出“正确”或“错误”；"
                "不要使用选项序号代替答案。"
            )

        ocr_section = ""
        if not options_auto_labeled:
            ocr_section = f"\nOCR原文：\n{raw_text[:800]}\n"
        explanation_note = ""
        if options_auto_labeled:
            explanation_note = (
                " 选项没有 A/B/C/D 标签，解析中也请使用“第一个选项”"
                "等中文序号指代选项，不要出现 A、B、C、D。"
            )
        check_section = ""
        if question_type in (
            "single_choice", "multiple_choice", "choice", "true_false"
        ):
            check_section = """
作答前必须完成以下核对（核对过程放在心里，解析里保留关键中间结果）：
- 选项编号 A/B/C/D 只是作答编号，不一定等于题干里的项目/人名；做依赖与资源检查时只看选项文本中实际选中的对象，不能把“选项 A”当成“项目 A”。
- 先列出题干全部硬约束：口径、依赖、互斥、资源上限、容量/时间单位和成本；计算“净完成量、净收益、净贡献”时，先扣除退款、补贴、支持成本等，不能只看支付单或毛收入。
- 选项是数值、比例或组合时，先写公式，再代入数字，至少保留一个中间值；逐项检查每个选项是否满足全部约束，不能只看总值最高或只看单一指标。
- 组合/方案题必须先排除不可交付的选项：若某方案依赖前置项，前置项必须同时入选并计入资源；依赖不满足、互斥冲突、资源/容量/时间窗口超限的方案，无论收益多高都先排除，再在可行方案中比较目标值。
- 答案确定后再复核一次：是否用到了所有关键数据？是否漏掉退款/成本/容量/依赖？计算出的差值是否与选项一致？
"""
        return f"""题型：{question_type}
题目：{question}

选项：
{options_text}
{ocr_section}
{check_section}
要求：
1. {answer_rule}
2. 严格按下面的格式输出（必须先写解析、最后写答案；最终答案必须与解析结论一致）：
解析：
1. <理由/依据>
2. <理由/依据>
3. <理由/依据>
答案：...
解析请用编号分点说明，最多 3 点，每点一句话；选择题指出正确项依据，必要时说明易错项。{explanation_note}"""

    def _parse_response(
        self, text: str, question_type: str, options: Dict,
        options_auto_labeled: bool = False,
        case_meta: Optional[Dict] = None,
        source: str = SOURCE_DEEPSEEK,
    ) -> Dict:
        if not text:
            return {
                "answer": "?",
                "detail": "空响应",
                "source": "api_error",
                "question_type": question_type,
            }

        if question_type == "case_collab":
            return self._parse_case_response(text, case_meta, source=source)

        if question_type == "open_ended":
            content = text.strip()
            content = re.sub(
                r'^(?:答案|回答|参考作答|作答)[：:]\s*', '', content
            )
            parts = re.split(
                r'\n\s*(?:解析|说明|理由)[：:]', content, maxsplit=1
            )
            answer_text = parts[0].strip()
            detail_text = parts[1].strip() if len(parts) > 1 else ""
            if not answer_text:
                return {
                    "answer": "?",
                    "detail": "空响应",
                    "source": "api_error",
                    "question_type": question_type,
                }
            return {
                "answer": answer_text[:2000],
                "detail": detail_text[:1000],
                "source": source,
                "question_type": question_type,
            }

        answer = self._extract_answer(
            text, question_type, options, options_auto_labeled
        )
        detail = ""

        # 提取解析（允许“解析：”后面跟多行分点说明）
        detail_patterns = [
            r'解析[：:]\s*(.+)',
            r'原因[：:]\s*(.+)',
            r'因为[：:]\s*(.+)',
        ]
        for pattern in detail_patterns:
            match = re.search(pattern, text, re.DOTALL)
            if match:
                detail = match.group(1).strip()
                break

        if not detail:
            colon_match = re.search(r'[：:](.+?)(?:\n|$)', text)
            if colon_match:
                potential = colon_match.group(1).strip()
                if potential and potential.upper() not in ['A', 'B', 'C', 'D']:
                    detail = potential

        detail = re.sub(r'\n\s*答案[：:]\s*.*$', '', detail, flags=re.DOTALL).strip()
        detail = detail[:1000] if detail else ""

        return {
            "answer": answer,
            "detail": detail,
            "source": source,
            "question_type": question_type,
        }

    def _find_case_header(self, content: str, patterns) -> Optional[re.Match]:
        best = None
        for pattern in patterns:
            match = re.search(pattern, content)
            if match and (best is None or match.start() < best.start()):
                best = match
        return best

    def _split_case_sections(self, content: str) -> Dict[str, str]:
        header_patterns = {
            "analysis": [
                r'【\s*当前分析(?:\s*[（(]\s*待验证\s*[)）])?\s*】',
                r'(?m)^\s*(?:#{1,3}\s*)?(?:\*\*|__)?\s*当前分析'
                r'(?:\s*[（(]\s*待验证\s*[)）])?\s*(?:\*\*|__)?\s*[:：]?\s*',
            ],
            "missing": [
                r'【\s*还缺(?:的)?数据\s*】',
                r'(?m)^\s*(?:#{1,3}\s*)?(?:\*\*|__)?\s*还缺(?:的)?数据'
                r'\s*(?:\*\*|__)?\s*[:：]?\s*',
            ],
            "thinking": [
                r'【\s*可追问(?:的)?(?:思考问题|思考点|问题|内容)?\s*】',
                r'【\s*除了数据(?:之外)?(?:还)?(?:可以|能)?追问(?:什么|的思考问题)?\s*】',
                r'(?m)^\s*(?:#{1,3}\s*)?(?:\*\*|__)?\s*可追问'
                r'(?:的)?(?:思考问题|思考点|问题|内容)?\s*(?:\*\*|__)?\s*[:：]?\s*',
                r'(?m)^\s*(?:#{1,3}\s*)?(?:\*\*|__)?\s*除了数据(?:之外)?'
                r'(?:还)?(?:可以|能)?追问(?:什么|的思考问题)?'
                r'\s*(?:\*\*|__)?\s*[:：]?\s*',
            ],
            "template": [
                r'【\s*(?:本轮)?提问模板\s*】',
                r'(?m)^\s*(?:#{1,3}\s*)?(?:\*\*|__)?\s*(?:本轮)?提问模板'
                r'\s*(?:\*\*|__)?\s*[:：]?\s*',
            ],
            "state": [
                r'【\s*(?:本轮)?状态(?:记忆|摘要)?\s*】',
                r'(?m)^\s*(?:#{1,3}\s*)?(?:\*\*|__)?\s*(?:本轮)?状态'
                r'(?:记忆|摘要)?\s*(?:\*\*|__)?\s*[:：]?\s*',
            ],
            "final": [
                r'【\s*最终判断\s*】',
                r'(?m)^\s*(?:#{1,3}\s*)?(?:\*\*|__)?\s*最终判断'
                r'\s*(?:\*\*|__)?\s*[:：]?\s*',
            ],
        }
        matches = []
        for key, patterns in header_patterns.items():
            match = self._find_case_header(content, patterns)
            if match:
                matches.append((key, match))
        matches.sort(key=lambda pair: pair[1].start())
        sections: Dict[str, str] = {}
        for index, (key, match) in enumerate(matches):
            end = matches[index + 1][1].start() if index + 1 < len(matches) else len(content)
            if end < match.end():
                end = match.end()
            sections[key] = content[match.end():end].strip()
        return sections

    def _parse_case_response(
        self, text: str, case_meta: Optional[Dict] = None,
        source: str = SOURCE_DEEPSEEK,
    ) -> Dict:
        """按轮次解析案例输出：收集轮给分析+缺口+提问，最后一轮给最终判断。"""
        content = (text or "").strip()
        if not content:
            return {
                "answer": "?", "detail": "空响应",
                "source": "api_error", "question_type": "case_collab",
                "case_stage": self._case_stage(case_meta),
                "case_round_role": self._case_round_role(case_meta),
            }

        sections = self._split_case_sections(content)

        if self._case_is_final(case_meta):
            final_text = sections.get("final", "").strip() or content
            return {
                "answer": final_text[:6000],
                "detail": "",
                "source": source,
                "question_type": "case_collab",
                "case_stage": "final",
                "case_round_role": self._case_round_role(case_meta),
            }

        analysis = sections.get("analysis", "").strip()
        missing = sections.get("missing", "").strip()
        thinking = sections.get("thinking", "").strip()
        template = sections.get("template", "").strip()
        state_text = sections.get("state", "").strip()

        detail_parts = []
        if analysis:
            detail_parts.append(f"【当前分析（待验证）】\n{analysis}")
        if missing:
            detail_parts.append(f"【还缺的数据】\n{missing}")
        if thinking:
            detail_parts.append(f"【可追问的思考问题】\n{thinking}")
        detail = "\n\n".join(detail_parts)

        if not template and not detail:
            # 完全没按标题输出时，至少把内容显示出来
            template = content
            detail = ""

        if not state_text:
            fallback_parts = []
            if analysis:
                fallback_parts.append("分析：" + analysis[:300])
            if missing:
                fallback_parts.append("仍缺：" + missing[:300])
            if thinking:
                fallback_parts.append("思考问题：" + thinking[:200])
            state_text = "\n".join(fallback_parts)

        return {
            "answer": template[:2000] or "（模型未返回本轮提问模板）",
            "detail": detail[:6000],
            "source": source,
            "question_type": "case_collab",
            "case_stage": "collecting",
            "case_round_role": self._case_round_role(case_meta),
            "case_state": state_text[:1500],
        }

    def _extract_ordinal_labels(self, candidate: str, options: Dict) -> list:
        """把“第三个选项/第3项”等中文序号转成内部选项标签。"""
        if not candidate or not options:
            return []
        keys = sorted(options.keys())
        matches = re.finditer(
            r'第\s*([0-9零一二三四五六七八九十两]+)\s*(?:个)?\s*'
            r'(?:选项|项)?(?!题|步|次|阶段|种)',
            candidate
        )
        labels = []
        for match in matches:
            position = cn_to_number(match.group(1))
            if position is None or not 1 <= position <= len(keys):
                continue
            label = keys[position - 1]
            if label not in labels:
                labels.append(label)
        labels.sort(key=keys.index)
        return labels

    def _extract_answer(
        self, text: str, question_type: str, options: Dict,
        options_auto_labeled: bool = False
    ) -> str:
        answer_line_matches = re.findall(
            r'答案[：:]\s*(.+?)(?=\n|解析[：:]|$)',
            text, re.IGNORECASE | re.DOTALL
        )
        # 新格式先解析、后答案；若模型仍先给出一版答案，
        # 取最后一个答案，确保使用推理后的最终结论。
        answer_line = answer_line_matches[-1].strip() if answer_line_matches else ""
        first_line = text.strip().splitlines()[0].strip() if text.strip() else ""
        candidate = answer_line or first_line

        if options_auto_labeled and options and question_type in (
            "single_choice", "multiple_choice", "choice"
        ):
            ordinal_labels = self._extract_ordinal_labels(candidate, options)
            if ordinal_labels:
                return ",".join(ordinal_labels)

        if question_type == "true_false":
            normalized = candidate.replace(" ", "")
            if re.search(r'(正确|对|√|是)', normalized):
                return "正确"
            if re.search(r'(错误|错|×|否)', normalized):
                return "错误"

        if question_type in ("single_choice", "multiple_choice", "choice") and options:
            known_labels = sorted(options.keys(), key=len, reverse=True)
            matched_labels = []
            for label in known_labels:
                if re.search(r'(?<![A-Za-z0-9])%s(?![A-Za-z0-9])' % re.escape(label), candidate, re.IGNORECASE):
                    matched_labels.append(label.upper())
            if matched_labels:
                unique_labels = []
                for label in matched_labels:
                    if label not in unique_labels:
                        unique_labels.append(label)
                return ",".join(unique_labels)

        if candidate:
            candidate = re.split(r'解析[：:]', candidate)[0].strip()
            candidate = candidate.strip('，,。.;； ')
            if candidate:
                return candidate[:300]

        return "?"
