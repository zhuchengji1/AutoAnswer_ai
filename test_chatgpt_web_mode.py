"""ChatGPT 网页主选 / DeepSeek 备选模式的离线测试（不联网、不启动浏览器）。"""

import os
import re
import tempfile
from unittest.mock import patch

from ai_solver import DeepSeekSolver
from chatgpt_web import (
    CHATGPT_NEW_CHAT_URL,
    ChatGPTConversationUnavailable,
    ChatGPTWebClient,
    ChatGPTWebError,
    ChatGPTWebPageRecoveryFailed,
    ChatGPTWebSubmissionUnconfirmed,
)
from llm_providers import (
    Completion,
    ChatGPTWebProvider,
    ProviderError,
    ProviderRouter,
    build_provider_router,
    normalize_provider_mode,
)


def test_router_falls_back_and_cools_down() -> bool:
    class FakeProvider:
        def __init__(self, source, failures=0):
            self.source = source
            self.failures = failures
            self.calls = 0

        def complete(self, **kwargs):
            self.calls += 1
            if self.calls <= self.failures:
                raise RuntimeError("simulated failure")
            return Completion(text=f"{self.source}-answer", source=self.source)

    now = [0.0]
    primary = FakeProvider("primary", failures=1)
    fallback = FakeProvider("fallback")
    router = ProviderRouter(
        [primary, fallback], failure_cooldown=30.0, clock=lambda: now[0]
    )

    first = router.complete(
        system_prompt="system", user_prompt="user", temperature=0.0,
        max_tokens=10, timeout=1.0,
    )
    second = router.complete(
        system_prompt="system", user_prompt="user", temperature=0.0,
        max_tokens=10, timeout=1.0,
    )
    cooled = (
        first.source == "fallback"
        and first.text == "fallback-answer"
        and second.source == "fallback"
        and primary.calls == 1
        and fallback.calls == 2
    )

    now[0] = 31.0
    third = router.complete(
        system_prompt="system", user_prompt="user", temperature=0.0,
        max_tokens=10, timeout=1.0,
    )
    recovered = third.source == "primary" and primary.calls == 2
    return cooled and recovered


def test_router_does_not_fallback_unconfirmed() -> bool:
    class Primary:
        source = "ChatGPT网页"

        def complete(self, **kwargs):
            raise ChatGPTWebSubmissionUnconfirmed("message may already be sent")

    class Fallback:
        source = "DeepSeek"

        def __init__(self):
            self.calls = 0

        def complete(self, **kwargs):
            self.calls += 1
            return Completion(text="fallback", source=self.source)

    fallback = Fallback()
    router = ProviderRouter([Primary(), fallback], failure_cooldown=30.0)
    try:
        router.complete(
            system_prompt="s",
            user_prompt="u",
            temperature=0.0,
            max_tokens=10,
            timeout=1.0,
        )
    except ChatGPTWebSubmissionUnconfirmed:
        return fallback.calls == 0
    return False


def test_router_all_failed() -> bool:
    class FailingProvider:
        source = "bad"

        def complete(self, **kwargs):
            raise RuntimeError("down")

    router = ProviderRouter([FailingProvider()], failure_cooldown=30.0)
    try:
        router.complete(
            system_prompt="s", user_prompt="u", temperature=0.0,
            max_tokens=1, timeout=1.0,
        )
    except ProviderError as exc:
        return "down" in str(exc)
    return False


def test_solver_uses_chatgpt_source() -> bool:
    class FakeChatGPTClient:
        def __init__(self):
            self.prompts = []
            self.image_paths = []

        def ask(self, prompt, image_path=None):
            self.prompts.append(prompt)
            self.image_paths.append(image_path)
            return "答案：B\n解析：风能属于可再生能源。"

    client = FakeChatGPTClient()
    solver = DeepSeekSolver(
        provider_mode="chatgpt_web_first",
        chatgpt_web_client=client,
    )
    result = solver.solve({
        "question": "下列哪一项属于可再生能源？",
        "options": {"A": "煤炭", "B": "风能", "C": "石油", "D": "天然气"},
        "question_type": "single_choice",
        "raw_text": "A. 煤炭\nB. 风能\nC. 石油\nD. 天然气",
        "is_valid": True,
    })
    return (
        result.get("answer") == "B"
        and result.get("source") == "ChatGPT网页"
        and result.get("detail", "").startswith("风能属于可再生能源")
        and len(client.prompts) == 1
        and client.image_paths == [None]
        and "你是答题助手" in client.prompts[0]
        and "下列哪一项属于可再生能源" in client.prompts[0]
    )


def test_solver_image_only_prompt() -> bool:
    class FakeChatGPTClient:
        def __init__(self):
            self.prompt = ""
            self.image_path = None

        def ask(self, prompt, image_path=None):
            self.prompt = prompt
            self.image_path = image_path
            return "答案：B\n解析：风能属于可再生能源。"

    client = FakeChatGPTClient()
    solver = DeepSeekSolver(
        provider_mode="chatgpt_web_first",
        chatgpt_web_client=client,
    )
    fd, image_path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        result = solver.solve({
            "question": "下列哪一项属于可再生能源？",
            "options": {"A": "煤炭", "B": "风能", "C": "石油", "D": "天然气"},
            "question_type": "single_choice",
            "raw_text": "A. 煤炭\nB. 风能\nC. 石油\nD. 天然气",
            "is_valid": True,
            "screenshot_path": image_path,
            "screenshot_index": 2,
            "screenshot_total": 3,
        })
    finally:
        try:
            os.remove(image_path)
        except OSError:
            pass
    return (
        result.get("answer") == "B"
        and result.get("source") == "ChatGPT网页"
        and client.image_path == image_path
        and "请只回答第 2 道题" in client.prompt
        and "可再生能源" not in client.prompt
        and "煤炭" not in client.prompt
        and "解析：" in client.prompt
        and "答案：" in client.prompt
    )


def test_provider_prompt_and_mode_aliases() -> bool:
    class FakeChatGPTClient:
        def __init__(self):
            self.prompt = ""

        def ask(self, prompt):
            self.prompt = prompt
            return "ok"

    client = FakeChatGPTClient()
    provider = ChatGPTWebProvider(client)
    result = provider.complete(
        system_prompt="system instruction",
        user_prompt="user question",
        temperature=0.0,
        max_tokens=10,
        timeout=1.0,
    )
    router = build_provider_router(
        "chatgpt_web_first",
        deepseek_web_client=None,
        chatgpt_web_client=client,
    )
    return (
        result.source == "ChatGPT网页"
        and result.text == "ok"
        and "system instruction" in client.prompt
        and "user question" in client.prompt
        and normalize_provider_mode("deepseek") == "deepseek"
        and normalize_provider_mode("chatgpt_web_only") == "chatgpt_web_only"
        and normalize_provider_mode("chatgpt_web") == "chatgpt_web_only"
        and normalize_provider_mode("chatgpt_web_first") == "chatgpt_web_first"
        and normalize_provider_mode("gpt_web_first") == "chatgpt_web_first"
        and normalize_provider_mode("unknown-mode") == "chatgpt_web_only"
        and len(router.providers) == 1
    )


def test_session_chat_reused() -> bool:
    class FakeConn:
        def close(self):
            pass

    class SessionClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.prepare_new_calls = 0
            self.reuse_calls = 0
            self.submitted = []
            self.state = {
                "url": "https://chatgpt.com/",
                "composerFound": True,
            }

        def _open_connection(self):
            return FakeConn()

        def _ensure_chat_page(self, conn):
            return self.state

        def _wait_for_ready(self, conn):
            return self.state

        def _prepare_new_chat(self, conn, current):
            self.prepare_new_calls += 1
            self.state = {
                "url": "https://chatgpt.com/new",
                "composerFound": True,
                "messages": [],
            }
            return self.state

        def _prepare_session_reuse(self, conn, current):
            self.reuse_calls += 1
            return current

        def _submit_and_wait(self, conn, prompt, initial_state=None,
                             image_path=None):
            self.submitted.append((prompt, image_path))
            self.state = {
                "url": "https://chatgpt.com/c/session-test",
                "composerFound": True,
                "messages": [],
            }
            return "ok"

    client = SessionClient()
    first = client.ask("第一题")
    second = client.ask("第二题")
    return (
        first == "ok"
        and second == "ok"
        and client.prepare_new_calls == 1
        and client.reuse_calls == 1
        and client.submitted == [("第一题", None), ("第二题", None)]
    )


def test_session_conversation_pinned() -> bool:
    class FakeConn:
        pass

    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    client._conversation_url = "https://chatgpt.com/c/session-one"
    navigated = []

    def navigate(conn, url):
        navigated.append(url)

    def wait_for_ready(conn):
        return {
            "url": client._conversation_url,
            "composerFound": True,
            "composerText": "",
            "composerHasAttachment": False,
            "generating": False,
        }

    client._navigate = navigate
    client._wait_for_ready = wait_for_ready
    current = {
        "url": "https://chatgpt.com/c/another-chat",
        "composerFound": True,
        "composerText": "",
        "composerHasAttachment": False,
        "generating": False,
    }
    state = client._prepare_session_reuse(FakeConn(), current)
    return (
        navigated == [client._conversation_url]
        and state.get("url") == client._conversation_url
    )


def test_new_chat_uses_new_route() -> bool:
    class FakeConn:
        pass

    class NewChatClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.navigated = []

        def _navigate(self, conn, url):
            self.navigated.append(url)

        def _state(self, conn, **kwargs):
            return {
                "url": CHATGPT_NEW_CHAT_URL,
                "composerFound": True,
                "messages": [],
            }

    client = NewChatClient()
    current = {
        "url": "https://chatgpt.com/c/old",
        "composerFound": True,
        "composerText": "",
        "composerHasAttachment": False,
        "generating": False,
    }
    with patch("chatgpt_web.time.sleep", return_value=None):
        state = client._prepare_new_chat(FakeConn(), current)
    return (
        client.navigated == [CHATGPT_NEW_CHAT_URL]
        and state.get("url") == CHATGPT_NEW_CHAT_URL
        and state.get("messages") == []
    )


def test_upload_waits_for_file_input() -> bool:
    class FakeConn:
        def __init__(self):
            self.methods = []

        def call(self, method, params, timeout=None):
            self.methods.append(method)
            if method == "Runtime.evaluate":
                return {"result": {"objectId": "file-input-node"}}
            if method == "DOM.setFileInputFiles":
                return {}
            raise AssertionError(method)

    class UploadClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.mark_calls = 0
            self.upload_checks = 0

        def _state(self, conn, focus=False, insert_text=None,
                   mark_file_input=False, upload_name=None):
            if mark_file_input:
                self.mark_calls += 1
                if self.mark_calls < 3:
                    return {"fileInputFound": False}
                return {
                    "fileInputFound": True,
                    "composerImageCount": 0,
                    "attachmentChipCount": 0,
                }
            if upload_name:
                self.upload_checks += 1
                return {
                    "uploadNameSeen": True,
                    "composerImageCount": 1,
                    "attachmentChipCount": 1,
                }
            return {}

    fd, image_path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        client = UploadClient()
        fake_conn = FakeConn()
        with patch("chatgpt_web.time.sleep", return_value=None):
            confirmed = client._upload_image(
                fake_conn,
                image_path,
                {"composerImageCount": 0, "attachmentChipCount": 0},
            )
    finally:
        try:
            os.remove(image_path)
        except OSError:
            pass
    return (
        client.mark_calls >= 3
        and client.upload_checks >= 1
        and confirmed.get("uploadNameSeen") is True
        and "DOM.setFileInputFiles" in fake_conn.methods
    )


def test_target_conversation_selected() -> bool:
    class FakeConn:
        def close(self):
            pass

    target = "https://chatgpt.com/c/older-payment-task"

    class TargetClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
                target_conversation_url=target,
            )
            self.target_calls = 0
            self.new_chat_calls = 0
            self.state = {
                "url": "https://chatgpt.com/",
                "composerFound": True,
                "composerText": "",
                "messages": [],
                "generating": False,
            }

        def _open_connection(self):
            return FakeConn()

        def _ensure_chat_page(self, conn):
            return self.state

        def _wait_for_ready(self, conn):
            return self.state

        def _prepare_target_conversation(self, conn, current):
            self.target_calls += 1
            self._conversation_url = target
            return dict(self.state, url=target, messages=[{"role": "user"}])

        def _prepare_new_chat(self, conn, current):
            self.new_chat_calls += 1
            return self.state

        def _submit_and_wait(self, conn, prompt, initial_state=None,
                             image_path=None):
            self._conversation_url = target
            return "ok"

    client = TargetClient()
    result = client.ask("请回答第一张截图。")
    return (
        result == "ok"
        and client.target_calls == 1
        and client.new_chat_calls == 0
        and client._conversation_url == target
        and client._session_chat_ready is True
    )


def test_new_chat_gets_time_title() -> bool:
    class FakeConn:
        def close(self):
            pass

    class TimeNamedClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.new_chat_calls = 0
            self.renamed = []
            self.navigated = []
            self.state = {
                "url": "https://chatgpt.com/",
                "composerFound": True,
                "composerText": "",
                "messages": [],
                "generating": False,
            }

        def _open_connection(self):
            return FakeConn()

        def _ensure_chat_page(self, conn):
            return self.state

        def _wait_for_ready(self, conn):
            return self.state

        def _navigate(self, conn, url):
            self.navigated.append(url)

        def _prepare_new_chat(self, conn, current):
            self.new_chat_calls += 1
            return self.state

        def _submit_and_wait(self, conn, prompt, initial_state=None,
                             image_path=None):
            self._conversation_url = (
                "https://chatgpt.com/c/time-new-chat"
            )
            return "ok"

        def _rename_conversation(self, conn, title):
            self.renamed.append(title)
            return True

    client = TimeNamedClient()
    result = client.ask("请回答第一张截图。")
    return (
        result == "ok"
        and client.new_chat_calls == 1
        and len(client.renamed) == 1
        and bool(re.fullmatch(
            r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}",
            client.renamed[0],
        ))
        and client._conversation_url == (
            "https://chatgpt.com/c/time-new-chat"
        )
        and client.navigated == [
            "https://chatgpt.com/c/time-new-chat"
        ]
    )


def test_target_unavailable_creates_time_named_chat() -> bool:
    class FakeConn:
        def close(self):
            pass

    class FallbackClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
                target_conversation_url=(
                    "https://chatgpt.com/c/missing-target"
                ),
            )
            self.target_calls = 0
            self.new_chat_calls = 0
            self.renamed = []
            self.navigated = []
            self.state = {
                "url": "https://chatgpt.com/",
                "composerFound": True,
                "composerText": "",
                "messages": [],
                "generating": False,
            }

        def _open_connection(self):
            return FakeConn()

        def _ensure_chat_page(self, conn):
            return self.state

        def _wait_for_ready(self, conn):
            return self.state

        def _navigate(self, conn, url):
            self.navigated.append(url)

        def _prepare_target_conversation(self, conn, current):
            self.target_calls += 1
            raise ChatGPTConversationUnavailable("target missing")

        def _prepare_new_chat(self, conn, current):
            self.new_chat_calls += 1
            return self.state

        def _submit_and_wait(self, conn, prompt, initial_state=None,
                             image_path=None):
            self._conversation_url = (
                "https://chatgpt.com/c/time-fallback"
            )
            return "ok"

        def _rename_conversation(self, conn, title):
            self.renamed.append(title)
            return True

    client = FallbackClient()
    result = client.ask("请回答第一张截图。")
    return (
        result == "ok"
        and client.target_calls == 1
        and client.new_chat_calls == 1
        and len(client.renamed) == 1
        and bool(re.fullmatch(
            r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}",
            client.renamed[0],
        ))
        and client._fallback_conversation_title == client.renamed[0]
        and client._pending_fallback_title is None
    )


def test_local_conversation_url_handling() -> bool:
    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    real = "https://chatgpt.com/c/11111111-2222-3333-4444-555555555555"
    local = (
        "https://chatgpt.com/c/"
        "local-chatgpt%3A00000000-0000-4000-8000-000000000000"
    )
    return (
        client._is_real_conversation_url(real) is True
        and client._is_local_conversation_url(local) is True
        and client._is_real_conversation_url(local) is False
        and client._is_real_conversation_url(
            "https://chatgpt.com/"
        ) is False
    )


def test_local_url_is_replaced_by_real_url() -> bool:
    class FakeConn:
        pass

    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    real = "https://chatgpt.com/c/11111111-2222-3333-4444-555555555555"
    client._conversation_url = (
        "https://chatgpt.com/c/"
        "local-chatgpt%3A00000000-0000-4000-8000-000000000000"
    )
    navigated = []
    client._navigate = lambda conn, url: navigated.append(url)
    state = client._prepare_session_reuse(
        FakeConn(),
        {
            "url": real,
            "composerFound": True,
            "composerText": "",
            "composerHasAttachment": False,
            "generating": False,
        },
    )
    return (
        navigated == []
        and client._conversation_url == real
        and state.get("url") == real
    )


def test_wait_for_real_conversation_url() -> bool:
    class FakeConn:
        pass

    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    states = [
        {
            "url": (
                "https://chatgpt.com/c/"
                "local-chatgpt%3A00000000-0000-4000-8000-000000000000"
            ),
            "composerFound": True,
        },
        {
            "url": (
                "https://chatgpt.com/c/"
                "11111111-2222-3333-4444-555555555555"
            ),
            "composerFound": True,
        },
    ]
    index = {"i": 0}

    def fake_state(conn, **kwargs):
        i = min(index["i"], len(states) - 1)
        index["i"] += 1
        return states[i]

    client._state = fake_state
    with patch("chatgpt_web.time.sleep", return_value=None):
        resolved = client._wait_for_real_conversation_url(
            FakeConn(), timeout=5.0
        )
    return (
        resolved is True
        and client._conversation_url == states[1]["url"]
    )


def test_message_ids_handle_virtualized_counts() -> bool:
    def message(role, mid, text):
        return {"role": role, "id": mid, "text": text}

    baseline = {
        "userCount": 1,
        "assistantCount": 2,
        "messages": [
            message("assistant", "old-a1", "old answer 1"),
            message("user", "old-u1", "old question"),
            message("assistant", "old-a2", "old answer 2"),
        ],
    }
    new_user_plateau = {
        "userCount": 1,
        "assistantCount": 2,
        "messages": [
            message("assistant", "old-a1", "old answer 1"),
            message("user", "old-u1", "old question"),
            message("user", "new-u2", "new question"),
        ],
    }
    new_assistant_plateau = {
        "userCount": 1,
        "assistantCount": 2,
        "messages": [
            message("user", "old-u1", "old question"),
            message("assistant", "old-a2", "old answer 2"),
            message("assistant", "new-a3", "new answer"),
        ],
    }
    same_rotated = {
        "userCount": 1,
        "assistantCount": 2,
        "messages": [
            message("user", "old-u1", "old question"),
            message("assistant", "old-a2", "old answer 2"),
        ],
    }
    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    return (
        client._has_new_user_message(baseline, new_user_plateau) is True
        and client._has_new_user_message(baseline, same_rotated) is False
        and client._find_new_assistant_message(
            baseline, new_user_plateau
        ) is None
        and (
            client._find_new_assistant_message(
                baseline, new_assistant_plateau
            ) or {}
        ).get("id") == "new-a3"
    )


def test_history_wait_uses_message_ids_after_refresh() -> bool:
    class FakeConn:
        pass

    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    states = [
        {"messages": [], "composerFound": True},
        {
            "messages": [
                {
                    "role": "user",
                    "id": "turn-1:0:user",
                    "text": "old question",
                },
                {
                    "role": "assistant",
                    "id": "turn-1:1:assistant",
                    "text": "old answer",
                },
            ],
            "composerFound": True,
        },
    ]
    index = {"i": 0}

    def fake_state(conn, **kwargs):
        i = min(index["i"], len(states) - 1)
        index["i"] += 1
        return states[i]

    client._state = fake_state
    with patch("chatgpt_web.time.sleep", return_value=None):
        state = client._wait_for_history_loaded(
            FakeConn(), states[0], timeout=5.0
        )
    return (
        len(state.get("messages") or []) == 2
        and state.get("messages")[1].get("id") == "turn-1:1:assistant"
    )


def test_page_failure_restarts_edge_and_retries() -> bool:
    class RecoveryClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.attempts = 0
            self.restarts = 0
            self.force_new_seen = []

        def _ask_once(self, prompt, timeout=None, image_path=None):
            self.attempts += 1
            self.force_new_seen.append(self._force_new_chat)
            if self.attempts == 1:
                raise TimeoutError("page hung")
            return "ok"

        def _restart_browser_for_recovery(self):
            self.restarts += 1
            self._force_new_chat = True
            return True

    client = RecoveryClient()
    result = client.ask("question")
    return (
        result == "ok"
        and client.attempts == 2
        and client.restarts == 1
        and client.force_new_seen == [False, True]
    )


def test_page_recovery_failure_is_fatal() -> bool:
    class FailingRecoveryClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.restarts = 0

        def _ask_once(self, prompt, timeout=None, image_path=None):
            raise TimeoutError("page hung")

        def _restart_browser_for_recovery(self):
            self.restarts += 1
            return False

    client = FailingRecoveryClient()
    try:
        client.ask("question")
    except ChatGPTWebPageRecoveryFailed as exc:
        return client.restarts == 1 and getattr(exc, "no_retry", False) is True
    return False


def test_upload_failure_is_recoverable() -> bool:
    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    return (
        client._is_recoverable_page_error(
            ChatGPTWebError("截图上传到 ChatGPT 未确认")
        ) is True
        and client._is_recoverable_page_error(
            ChatGPTWebError("ChatGPT 输入框里已有未发送的草稿或附件")
        ) is False
    )


def test_broken_conversation_starts_new_chat() -> bool:
    class FakeConn:
        def close(self):
            pass

    class BrokenPageClient(ChatGPTWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.new_chat_calls = 0
            self.state = {
                "url": "https://chatgpt.com/c/broken",
                "composerFound": False,
                "conversationUnavailable": True,
                "messages": [],
                "generating": False,
            }

        def _open_connection(self):
            return FakeConn()

        def _ensure_chat_page(self, conn):
            return self.state

        def _wait_for_ready(self, conn):
            raise ChatGPTConversationUnavailable("conversation failed to load")

        def _state(self, conn, **kwargs):
            return self.state

        def _start_new_chat_session(self, conn, current=None):
            self.new_chat_calls += 1
            self._session_chat_ready = True
            self._conversation_url = None
            self._pending_fallback_title = "new-title"
            return {
                "url": "https://chatgpt.com/new",
                "composerFound": True,
                "messages": [],
                "generating": False,
                "userCount": 0,
                "assistantCount": 0,
            }

        def _submit_and_wait(self, conn, prompt, initial_state=None,
                             image_path=None):
            return "ok"

    client = BrokenPageClient()
    result = client.ask("question")
    return result == "ok" and client.new_chat_calls == 1


def test_unconfirmed_submission_is_not_retried() -> bool:
    class Client:
        def __init__(self):
            self.calls = 0

        def ask(self, prompt, **kwargs):
            self.calls += 1
            raise ChatGPTWebSubmissionUnconfirmed(
                "message may already have been sent"
            )

    client = Client()
    solver = DeepSeekSolver(
        provider_mode="chatgpt_web_only",
        chatgpt_web_client=client,
    )
    result = solver._call_api_with_retry(  # pylint: disable=protected-access
        "question", {}, "single_choice", "question",
    )
    return (
        client.calls == 1
        and result.get("source") == "error"
        and result.get("fatal") is True
    )


def test_unconfirmed_client_blocks_further_sends() -> bool:
    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    client._send_state_uncertain = True
    try:
        client.ask("question")
    except ChatGPTWebSubmissionUnconfirmed:
        return True
    return False


def test_target_conversation_loader_checks_url() -> bool:
    class FakeConn:
        pass

    target = "https://chatgpt.com/c/older-payment-task"
    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
        target_conversation_url=target,
    )
    navigated = []

    def navigate(conn, url):
        navigated.append(url)

    def wait_for_ready(conn):
        return {
            "url": target,
            "composerFound": True,
            "composerText": "",
            "composerHasAttachment": False,
            "generating": False,
        }

    client._navigate = navigate
    client._wait_for_ready = wait_for_ready
    state = client._prepare_target_conversation(
        FakeConn(),
        {
            "url": "https://chatgpt.com/",
            "composerFound": True,
            "composerText": "",
            "composerHasAttachment": False,
            "generating": False,
        },
    )
    return (
        navigated == [target]
        and state.get("url") == target
        and client._conversation_url == target
    )


def test_rename_conversation_uses_internal_patch() -> bool:
    class FakeConn:
        pass

    client = ChatGPTWebClient(
        cdp_url="http://127.0.0.1:1",
        new_chat_per_session=True,
    )
    client._conversation_url = (
        "https://chatgpt.com/c/older-payment-task"
    )
    expressions = []

    def fake_eval(conn, expression, timeout=None, await_promise=False):
        expressions.append((expression, await_promise))
        return {"ok": True, "status": 200}

    client._eval = fake_eval
    renamed = client._rename_conversation(
        FakeConn(), "2026-12-27 20:05:00"
    )
    expression, await_promise = expressions[0]
    return (
        renamed is True
        and await_promise is True
        and "older-payment-task" in expression
        and "2026-12-27 20:05:00" in expression
        and "/backend-api/conversation/" in expression
        and "method: 'PATCH'" in expression
        and "accessToken" in expression
    )


def main() -> int:
    checks = [
        ("router fallback/cooldown", test_router_falls_back_and_cools_down),
        ("router does not fallback unconfirmed",
         test_router_does_not_fallback_unconfirmed),
        ("router all failed", test_router_all_failed),
        ("solver ChatGPT source", test_solver_uses_chatgpt_source),
        ("solver image-only prompt", test_solver_image_only_prompt),
        ("provider prompt/mode", test_provider_prompt_and_mode_aliases),
        ("session chat reused", test_session_chat_reused),
        ("session conversation pinned", test_session_conversation_pinned),
        ("new chat uses /new", test_new_chat_uses_new_route),
        ("new chat gets time title",
         test_new_chat_gets_time_title),
        ("target conversation selected",
         test_target_conversation_selected),
        ("target unavailable -> time-named fallback",
         test_target_unavailable_creates_time_named_chat),
        ("local vs real conversation URL",
         test_local_conversation_url_handling),
        ("local URL replaced by real URL",
         test_local_url_is_replaced_by_real_url),
        ("wait for real conversation URL",
         test_wait_for_real_conversation_url),
        ("message IDs handle virtualized counts",
         test_message_ids_handle_virtualized_counts),
        ("history wait after page refresh",
         test_history_wait_uses_message_ids_after_refresh),
        ("broken conversation starts new chat",
         test_broken_conversation_starts_new_chat),
        ("page failure restarts Edge and retries",
         test_page_failure_restarts_edge_and_retries),
        ("page recovery failure is fatal",
         test_page_recovery_failure_is_fatal),
        ("upload failure is recoverable",
         test_upload_failure_is_recoverable),
        ("unconfirmed submission is not retried",
         test_unconfirmed_submission_is_not_retried),
        ("unconfirmed submission blocks further sends",
         test_unconfirmed_client_blocks_further_sends),
        ("target conversation loader", test_target_conversation_loader_checks_url),
        ("rename fallback conversation",
         test_rename_conversation_uses_internal_patch),
        ("upload waits for file input", test_upload_waits_for_file_input),
    ]
    ok = True
    for name, check in checks:
        passed = check()
        print(("PASS" if passed else "FAIL") + " " + name)
        ok = ok and passed
    print("ALL PASS" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
