"""DeepSeek 网页提供方、备用路由和一次性对话的离线测试。"""

import os
import tempfile
from unittest.mock import patch

from deepseek_web import DeepSeekWebClient
from llm_providers import (
    DeepSeekWebProvider,
    build_provider_router,
    normalize_provider_mode,
)


def test_no_deepseek_api_remains() -> bool:
    import config
    import llm_providers

    return (
        not hasattr(config, "DEEPSEEK_API_KEY")
        and not hasattr(config, "DEEPSEEK_BASE_URL")
        and not hasattr(llm_providers, "DeepSeekProvider")
        and hasattr(llm_providers, "DeepSeekWebProvider")
    )


def test_deepseek_web_provider_prompt() -> bool:
    class FakeDeepSeekClient:
        def __init__(self):
            self.calls = []

        def ask(self, prompt, image_path=None):
            self.calls.append((prompt, image_path))
            return "答案：B\n解析：测试"

    client = FakeDeepSeekClient()
    provider = DeepSeekWebProvider(client)
    result = provider.complete(
        system_prompt="system instruction",
        user_prompt="OCR user question",
        temperature=0.0,
        max_tokens=10,
        timeout=1.0,
        image_path="/tmp/question.png",
        image_prompt="image only instruction",
    )
    prompt, image_path = client.calls[0]
    return (
        result.source == "DeepSeek"
        and result.text == "答案：B\n解析：测试"
        and image_path == "/tmp/question.png"
        and "system instruction" in prompt
        and "image only instruction" in prompt
        and "OCR user question" not in prompt
    )


def test_chatgpt_falls_back_to_deepseek_web() -> bool:
    class FailingChatGPT:
        def ask(self, prompt, image_path=None):
            raise RuntimeError("chatgpt unavailable")

    class FakeDeepSeekClient:
        def __init__(self):
            self.calls = []

        def ask(self, prompt, image_path=None):
            self.calls.append((prompt, image_path))
            return "答案：C\n解析：fallback"

    chatgpt = FailingChatGPT()
    deepseek = FakeDeepSeekClient()
    router = build_provider_router(
        "chatgpt_web_first",
        deepseek_web_client=deepseek,
        chatgpt_web_client=chatgpt,
        failure_cooldown=30.0,
    )
    result = router.complete(
        system_prompt="system",
        user_prompt="OCR question",
        temperature=0.0,
        max_tokens=10,
        timeout=1.0,
        image_path="/tmp/question.png",
        image_prompt="image prompt",
    )
    return (
        result.source == "DeepSeek"
        and result.text == "答案：C\n解析：fallback"
        and len(deepseek.calls) == 1
        and deepseek.calls[0][1] == "/tmp/question.png"
        and "OCR question" not in deepseek.calls[0][0]
    )


def test_chatgpt_only_does_not_call_deepseek() -> bool:
    class FakeChatGPT:
        def ask(self, prompt, image_path=None):
            return "答案：A\n解析：ChatGPT only"

    class FakeDeepSeek:
        def __init__(self):
            self.calls = 0

        def ask(self, prompt, image_path=None):
            self.calls += 1
            return "should not be called"

    deepseek = FakeDeepSeek()
    router = build_provider_router(
        "chatgpt_web_only",
        deepseek_web_client=deepseek,
        chatgpt_web_client=FakeChatGPT(),
    )
    result = router.complete(
        system_prompt="system",
        user_prompt="question",
        temperature=0.0,
        max_tokens=10,
        timeout=1.0,
    )
    return (
        len(router.providers) == 1
        and result.source == "ChatGPT网页"
        and deepseek.calls == 0
    )


def test_deepseek_only_mode() -> bool:
    class FakeDeepSeekClient:
        def ask(self, prompt, image_path=None):
            return "ok"

    router = build_provider_router(
        "deepseek", deepseek_web_client=FakeDeepSeekClient()
    )
    return (
        normalize_provider_mode("deepseek") == "deepseek"
        and normalize_provider_mode("") == "chatgpt_web_only"
        and len(router.providers) == 1
        and isinstance(router.providers[0], DeepSeekWebProvider)
    )


def test_session_reuses_one_chat() -> bool:
    class FakeConn:
        def close(self):
            pass

    class SessionClient(DeepSeekWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.prepare_new_calls = 0
            self.reuse_calls = 0
            self.submitted = []
            self.state = {
                "url": "https://chat.deepseek.com/",
                "composerFound": True,
                "composerText": "",
                "messageCount": 0,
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
                "url": "https://chat.deepseek.com/",
                "composerFound": True,
                "composerText": "",
                "messageCount": 0,
            }
            return self.state

        def _prepare_session_reuse(self, conn, current):
            self.reuse_calls += 1
            return current

        def _submit_and_wait(self, conn, prompt, initial_state=None,
                             image_path=None):
            self.submitted.append((prompt, image_path))
            self.state = {
                "url": "https://chat.deepseek.com/a/chat/s/session-test",
                "composerFound": True,
                "composerText": "",
                "messageCount": 2,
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
        and client._session_chat_ready is True
    )


def test_prepare_new_chat_clicks_new_conversation() -> bool:
    class FakeConn:
        pass

    class NewChatClient(DeepSeekWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.clicked = 0
            self.navigated = []
            self.fresh = False

        def _state(self, conn, **kwargs):
            return {
                "url": "https://chat.deepseek.com/" if self.fresh
                else "https://chat.deepseek.com/a/chat/s/old",
                "composerFound": True,
                "composerText": "",
                "messageCount": 0 if self.fresh else 2,
                "generating": False,
                "isFresh": self.fresh,
            }

        def _click_new_chat(self, conn):
            self.clicked += 1
            self.fresh = True
            return {"clicked": True, "label": "开启新对话"}

        def _navigate(self, conn, url):
            self.navigated.append(url)

    client = NewChatClient()
    current = {
        "url": "https://chat.deepseek.com/a/chat/s/old",
        "composerFound": True,
        "composerText": "",
        "messageCount": 2,
        "generating": False,
        "isFresh": False,
    }
    with patch("deepseek_web.time.sleep", return_value=None):
        state = client._prepare_new_chat(FakeConn(), current)
    return (
        client.clicked == 1
        and client.navigated == []
        and state.get("isFresh") is True
        and state.get("messageCount") == 0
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

    class UploadClient(DeepSeekWebClient):
        def __init__(self):
            super().__init__(
                cdp_url="http://127.0.0.1:1",
                new_chat_per_session=True,
            )
            self.mark_calls = 0
            self.upload_checks = 0

        def _state(self, conn, focus=False, upload_name=None,
                   mark_file_input=False):
            if mark_file_input:
                self.mark_calls += 1
                return {"fileInputFound": self.mark_calls >= 3}
            if upload_name:
                self.upload_checks += 1
                return {
                    "uploadNameSeen": True,
                    "uploadPreviewCount": 1,
                    "uploading": False,
                }
            return {}

    fd, image_path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        client = UploadClient()
        fake_conn = FakeConn()
        with patch("deepseek_web.time.sleep", return_value=None):
            confirmed = client._upload_image(
                fake_conn,
                image_path,
                {"uploadPreviewCount": 0},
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


def main() -> int:
    checks = [
        ("deepseek API removed", test_no_deepseek_api_remains),
        ("deepseek provider prompt", test_deepseek_web_provider_prompt),
        ("chatgpt fallback to deepseek web",
         test_chatgpt_falls_back_to_deepseek_web),
        ("chatgpt-only mode skips deepseek",
         test_chatgpt_only_does_not_call_deepseek),
        ("deepseek-only mode", test_deepseek_only_mode),
        ("deepseek one session chat", test_session_reuses_one_chat),
        ("deepseek new chat", test_prepare_new_chat_clicks_new_conversation),
        ("deepseek upload file input", test_upload_waits_for_file_input),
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
