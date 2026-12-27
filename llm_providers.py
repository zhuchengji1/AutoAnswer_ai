"""AI 网页提供方与主备切换。

ChatGPT 通过 `chatgpt_web.ChatGPTWebClient` 驱动已经登录的 ChatGPT 网页，
DeepSeek 通过 `deepseek_web.DeepSeekWebClient` 驱动已经登录的 DeepSeek 网页。
两者都包装成相同的 `complete()` 接口，由 `ProviderRouter` 按配置的顺序调用。
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List

logger = logging.getLogger(__name__)

SOURCE_DEEPSEEK = "DeepSeek"
SOURCE_CHATGPT_WEB = "ChatGPT网页"
AI_ANSWER_SOURCES = frozenset({SOURCE_DEEPSEEK, SOURCE_CHATGPT_WEB})

MODE_DEEPSEEK = "deepseek"
MODE_CHATGPT_WEB_ONLY = "chatgpt_web_only"
MODE_CHATGPT_WEB_FIRST = "chatgpt_web_first"
SUPPORTED_PROVIDER_MODES = (
    MODE_CHATGPT_WEB_ONLY, MODE_CHATGPT_WEB_FIRST, MODE_DEEPSEEK
)
# 兼容旧配置名：deepseek 现在表示 DeepSeek 网页，不再调用 DeepSeek API。
# 默认只用 ChatGPT 网页；DeepSeek 备选需要用户显式选择 chatgpt_web_first。
_PROVIDER_MODE_ALIASES = {
    "chatgpt": MODE_CHATGPT_WEB_ONLY,
    "gpt": MODE_CHATGPT_WEB_ONLY,
    "chatgpt_web": MODE_CHATGPT_WEB_ONLY,
    "gpt_web": MODE_CHATGPT_WEB_ONLY,
    "gpt_web_first": MODE_CHATGPT_WEB_FIRST,
}


def normalize_provider_mode(value: Any) -> str:
    """把配置值规范化为受支持的模式；未知值回退到只用 ChatGPT 网页。"""
    mode = str(value or "").strip().lower()
    if not mode:
        return MODE_CHATGPT_WEB_ONLY
    mode = _PROVIDER_MODE_ALIASES.get(mode, mode)
    if mode in SUPPORTED_PROVIDER_MODES:
        return mode
    logger.warning(
        "未知 AI_PROVIDER_MODE=%r，将使用 %s",
        value, MODE_CHATGPT_WEB_ONLY,
    )
    return MODE_CHATGPT_WEB_ONLY


def provider_mode_label(mode: str) -> str:
    normalized = normalize_provider_mode(mode)
    if normalized == MODE_CHATGPT_WEB_FIRST:
        return "ChatGPT网页（主选） → DeepSeek网页（备选）"
    if normalized == MODE_DEEPSEEK:
        return "DeepSeek网页"
    return "ChatGPT网页（仅主选，未启用 DeepSeek 备选）"


@dataclass
class Completion:
    """一次模型调用的结果，源标签用于悬浮窗和统计。"""

    text: str
    source: str
    raw: Any = None


class ProviderError(RuntimeError):
    """所有可配置的提供方都调用失败。"""


class ChatGPTWebProvider:
    """通过 CDP 驱动外部 ChatGPT 网页的提供方。"""

    source = SOURCE_CHATGPT_WEB

    def __init__(self, client):
        self.client = client

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
        timeout: float,
        image_path=None,
        image_prompt=None,
    ) -> Completion:
        # 图片模式下只发送截图和格式指令，不把 OCR 题目文字发给 ChatGPT。
        if image_path and image_prompt is not None:
            content_prompt = image_prompt
            ask_kwargs = {"image_path": image_path}
        else:
            content_prompt = user_prompt
            ask_kwargs = {}
        # 网页对话没有独立的 system role；把系统要求作为同一条消息的开头。
        prompt = (
            f"{system_prompt.strip()}\n\n{content_prompt.strip()}"
            if system_prompt and system_prompt.strip()
            else content_prompt.strip()
        )
        if not prompt:
            raise ProviderError("提示词为空")
        text = self.client.ask(prompt, **ask_kwargs)
        text = str(text or "").strip()
        if not text:
            raise ProviderError("ChatGPT网页返回空响应")
        return Completion(text=text, source=self.source)


class DeepSeekWebProvider:
    """通过 CDP 驱动外部 DeepSeek 网页的提供方。"""

    source = SOURCE_DEEPSEEK

    def __init__(self, client):
        self.client = client

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
        timeout: float,
        image_path=None,
        image_prompt=None,
    ) -> Completion:
        if image_path and image_prompt is not None:
            content_prompt = image_prompt
            ask_kwargs = {"image_path": image_path}
        else:
            content_prompt = user_prompt
            ask_kwargs = {}
        prompt = (
            f"{system_prompt.strip()}\n\n{content_prompt.strip()}"
            if system_prompt and system_prompt.strip()
            else content_prompt.strip()
        )
        if not prompt:
            raise ProviderError("提示词为空")
        text = self.client.ask(prompt, **ask_kwargs)
        text = str(text or "").strip()
        if not text:
            raise ProviderError("DeepSeek网页返回空响应")
        return Completion(text=text, source=self.source)


class ProviderRouter:
    """按顺序调用提供方；非最后一个失败后，冷却期内直接走备选。"""

    def __init__(
        self,
        providers: List[Any],
        failure_cooldown: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not providers:
            raise ValueError("至少需要一个 AI 提供方")
        self.providers = list(providers)
        self.failure_cooldown = max(0.0, float(failure_cooldown))
        self._clock = clock
        self._unavailable_until: Dict[int, float] = {}

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
        timeout: float,
        image_path=None,
        image_prompt=None,
    ) -> Completion:
        failures: List[str] = []
        last_index = len(self.providers) - 1
        for index, provider in enumerate(self.providers):
            now = self._clock()
            if index < last_index and now < self._unavailable_until.get(index, 0.0):
                failures.append(f"{provider.source}: 主选暂不可用（冷却中）")
                continue
            try:
                result = provider.complete(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout,
                    image_path=image_path,
                    image_prompt=image_prompt,
                )
            except Exception as exc:  # pylint: disable=broad-except
                failures.append(f"{provider.source}: {exc}")
                if getattr(exc, "no_retry", False):
                    # 消息可能已发送但无法确认；不能自动重试，也不能换备选
                    # 再发一遍，否则会在两个网站各重复提问一次。
                    logger.error(
                        "%s 发送状态未确认，停止自动重试/回退：%s",
                        provider.source, exc,
                    )
                    raise
                if index < last_index:
                    self._unavailable_until[index] = (
                        self._clock() + self.failure_cooldown
                    )
                    logger.warning(
                        "%s 调用失败，改用备选 %s：%s",
                        provider.source,
                        self.providers[index + 1].source,
                        exc,
                    )
                else:
                    logger.error("%s 调用失败：%s", provider.source, exc)
                continue

            if result is None or not str(getattr(result, "text", "")).strip():
                failures.append(f"{provider.source}: 返回空响应")
                if index < last_index:
                    self._unavailable_until[index] = (
                        self._clock() + self.failure_cooldown
                    )
                continue
            result.text = str(result.text).strip()
            if index > 0:
                logger.info("已使用备选提供方：%s", provider.source)
            return result

        raise ProviderError("；".join(failures) or "没有可用的 AI 提供方")


def build_provider_router(
    mode: str,
    deepseek_web_client=None,
    chatgpt_web_client=None,
    failure_cooldown: float = 30.0,
) -> ProviderRouter:
    """按模式构建 ChatGPT 网页 / DeepSeek 网页提供方列表。

    - chatgpt_web_only：只用 ChatGPT，不启动也不调用 DeepSeek。
    - chatgpt_web_first：ChatGPT 主选，用户显式启用时才发生 DeepSeek 回退。
    - deepseek：只用 DeepSeek。
    """
    mode = normalize_provider_mode(mode)
    providers: List[Any] = []
    if mode in (MODE_CHATGPT_WEB_ONLY, MODE_CHATGPT_WEB_FIRST):
        if chatgpt_web_client is None:
            raise ValueError(f"{mode} 模式需要 ChatGPT 网页客户端")
        providers.append(ChatGPTWebProvider(chatgpt_web_client))
    if mode in (MODE_CHATGPT_WEB_FIRST, MODE_DEEPSEEK):
        if deepseek_web_client is not None:
            providers.append(DeepSeekWebProvider(deepseek_web_client))
        elif mode == MODE_DEEPSEEK:
            raise ValueError("deepseek 模式需要 DeepSeek 网页客户端")
    return ProviderRouter(providers, failure_cooldown=failure_cooldown)
