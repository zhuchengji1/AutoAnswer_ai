"""Offline checks for auto-starting the dedicated ChatGPT Edge browser."""

import tempfile
from unittest.mock import patch

import chatgpt_browser as cb


def test_port_parsing():
    assert cb._cdp_port("http://127.0.0.1:9222") == 9222
    assert cb._cdp_port("http://localhost:9223/") == 9223
    assert cb._cdp_port("http://example.com:9222") is None
    assert cb._cdp_port("http://127.0.0.1") is None
    print("PASS cdp port parsing")


def test_edge_command():
    command = cb.build_edge_command(
        edge_path=r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        port=9222,
        profile_dir=r"C:\Users\test\AppData\Local\AutoAnswer_ai\chatgpt-browser-profile",
        chat_url="https://chatgpt.com/",
    )
    assert command[0].endswith("msedge.exe")
    assert "--remote-debugging-port=9222" in command
    assert "--remote-debugging-address=127.0.0.1" in command
    assert any(part.startswith("--user-data-dir=") for part in command)
    assert "--disable-background-timer-throttling" in command
    assert "--disable-renderer-backgrounding" in command
    assert "--disable-backgrounding-occluded-windows" in command
    assert command[-1] == "https://chatgpt.com/"
    print("PASS edge command")


def test_already_available_does_not_launch():
    with patch.object(cb, "cdp_is_available", return_value=True), \
            patch.object(cb, "_launch_edge") as launch:
        assert cb.ensure_chatgpt_browser("http://127.0.0.1:9222") is True
        launch.assert_not_called()
    print("PASS already available")


def test_auto_launch_disabled():
    with patch.object(cb, "cdp_is_available", return_value=False), \
            patch.object(cb, "_launch_edge") as launch:
        assert cb.ensure_chatgpt_browser(
            "http://127.0.0.1:9222", auto_launch=False
        ) is False
        launch.assert_not_called()
    print("PASS auto launch disabled")


def test_remote_cdp_never_launches():
    with patch.object(cb, "cdp_is_available", return_value=False), \
            patch.object(cb, "find_edge_executable") as find, \
            patch.object(cb, "_launch_edge") as launch:
        assert cb.ensure_chatgpt_browser("http://example.com:9222") is False
        find.assert_not_called()
        launch.assert_not_called()
    print("PASS remote cdp")


def test_launch_and_wait():
    state = {"launched": False, "commands": []}

    def probe(_url):
        return state["launched"]

    def fake_launch(command):
        state["launched"] = True
        state["commands"].append(command)
        return object()

    with tempfile.TemporaryDirectory() as tmp:
        with patch.object(cb, "cdp_is_available", side_effect=probe), \
                patch.object(
                    cb, "find_edge_executable",
                    return_value=r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                ), \
                patch.object(cb, "_launch_edge", side_effect=fake_launch), \
                patch.object(cb.time, "sleep", return_value=None):
            ok = cb.ensure_chatgpt_browser(
                "http://127.0.0.1:9222",
                wait_seconds=5.0,
                profile_dir=tmp,
            )
    assert ok is True
    assert state["launched"] is True
    command = state["commands"][0]
    assert "--remote-debugging-port=9222" in command
    assert f"--user-data-dir={tmp}" in command
    assert command[-1] == "https://chatgpt.com/"
    print("PASS launch and wait")


def test_missing_edge_does_not_launch():
    with patch.object(cb, "cdp_is_available", return_value=False), \
            patch.object(cb, "find_edge_executable", return_value=None), \
            patch.object(cb, "_launch_edge") as launch:
        assert cb.ensure_chatgpt_browser("http://127.0.0.1:9222") is False
        launch.assert_not_called()
    print("PASS missing edge")


def test_main_auto_launch_wiring():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # main.py imports onnxruntime before PyQt5 on purpose (Windows/Python 3.14);
    # import it before touching PyQt5 in this test process.
    import main
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])

    class FakeSolver:
        def __init__(self, **kwargs):
            self.provider_mode = kwargs.get("provider_mode")

    calls = []
    original_ensure = main.ensure_chatgpt_browser
    original_solver = main.DeepSeekSolver
    original_deepseek_client = main.DeepSeekWebClient
    original_mode = main.AI_PROVIDER_MODE
    original_auto = main.CHATGPT_WEB_AUTO_LAUNCH_EDGE

    deepseek_instances = []

    class FakeDeepSeekClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.ensure_calls = 0
            deepseek_instances.append(self)

        def ensure_tab(self):
            self.ensure_calls += 1
            return True

    try:
        main.ensure_chatgpt_browser = lambda **kwargs: calls.append(kwargs) or True
        main.DeepSeekSolver = FakeSolver
        main.DeepSeekWebClient = FakeDeepSeekClient

        main.AI_PROVIDER_MODE = "chatgpt_web_only"
        main.CHATGPT_WEB_AUTO_LAUNCH_EDGE = True
        solver = main.CaptureThread()._init_ai_solver()
        assert solver.provider_mode == "chatgpt_web_only"
        assert len(calls) == 1
        assert deepseek_instances == []

        calls.clear()
        main.AI_PROVIDER_MODE = "chatgpt_web_first"
        main.CHATGPT_WEB_AUTO_LAUNCH_EDGE = True
        solver = main.CaptureThread()._init_ai_solver()
        assert solver.provider_mode == "chatgpt_web_first"
        assert len(calls) == 1
        assert len(deepseek_instances) == 1
        assert deepseek_instances[0].ensure_calls == 1

        calls.clear()
        main.CHATGPT_WEB_AUTO_LAUNCH_EDGE = False
        solver = main.CaptureThread()._init_ai_solver()
        assert solver.provider_mode == "chatgpt_web_first"
        assert len(calls) == 0

        calls.clear()
        main.AI_PROVIDER_MODE = "deepseek"
        main.CHATGPT_WEB_AUTO_LAUNCH_EDGE = True
        solver = main.CaptureThread()._init_ai_solver()
        assert solver.provider_mode == "deepseek"
        assert len(calls) == 1
    finally:
        main.ensure_chatgpt_browser = original_ensure
        main.DeepSeekSolver = original_solver
        main.DeepSeekWebClient = original_deepseek_client
        main.AI_PROVIDER_MODE = original_mode
        main.CHATGPT_WEB_AUTO_LAUNCH_EDGE = original_auto
    print("PASS main wiring")


if __name__ == "__main__":
    test_port_parsing()
    test_edge_command()
    test_already_available_does_not_launch()
    test_auto_launch_disabled()
    test_remote_cdp_never_launches()
    test_launch_and_wait()
    test_missing_edge_does_not_launch()
    test_main_auto_launch_wiring()
    print("ALL PASS")
