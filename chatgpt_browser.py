"""按需启动网页模式使用的独立 Microsoft Edge 调试浏览器。"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
import urllib.parse
from typing import List, Optional

from browser_cdp import http_json

logger = logging.getLogger(__name__)

DEFAULT_CHATGPT_URL = "https://chatgpt.com/"
_DEFAULT_PROFILE_DIRNAME = os.path.join(
    "AutoAnswer_ai", "chatgpt-browser-profile"
)
_POLL_INTERVAL = 0.5


def find_edge_executable() -> Optional[str]:
    """返回本机 Microsoft Edge 可执行文件路径；找不到返回 None。"""
    candidates: List[str] = []
    if os.name == "nt":
        for env_name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            root = os.environ.get(env_name)
            if root:
                candidates.append(
                    os.path.join(
                        root, "Microsoft", "Edge", "Application", "msedge.exe"
                    )
                )
    for name in ("msedge.exe", "microsoft-edge", "microsoft-edge-stable"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    seen = set()
    for candidate in candidates:
        if not candidate:
            continue
        normalized = os.path.normcase(os.path.abspath(candidate))
        if normalized in seen:
            continue
        seen.add(normalized)
        if os.path.isfile(candidate):
            return candidate
    return None


def _default_profile_dir() -> str:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return os.path.join(local_app_data, _DEFAULT_PROFILE_DIRNAME)
    return os.path.join(
        os.path.expanduser("~"), ".autoanswer_ai", "chatgpt-browser-profile"
    )


def _cdp_port(cdp_url: str) -> Optional[int]:
    """从本机 CDP URL 中取出调试端口；非本机地址返回 None。"""
    try:
        parsed = urllib.parse.urlparse(cdp_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return None
        if parsed.hostname not in ("127.0.0.1", "localhost"):
            return None
        return parsed.port
    except ValueError:
        return None


def cdp_is_available(cdp_url: str, timeout: float = 1.5) -> bool:
    """探测本机调试端口是否已经可用。"""
    try:
        http_json(cdp_url, "/json/version", timeout=timeout)
        return True
    except Exception:  # pylint: disable=broad-except
        return False


def build_edge_command(
    edge_path: str,
    port: int,
    profile_dir: str,
    chat_url: str,
    *,
    headless: bool = False,
) -> List[str]:
    """构造与 start_chatgpt_browser.bat 一致的 Edge 启动参数。"""
    command = [
        edge_path,
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--disable-features=SessionRestore",
        "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding",
        "--disable-backgrounding-occluded-windows",
    ]
    if headless:
        command.append("--headless=new")
    command.extend(["--new-window", chat_url or DEFAULT_CHATGPT_URL])
    return command


def _launch_edge(command: List[str]) -> Optional[subprocess.Popen]:
    """分离启动 Edge，不阻塞也不占用 AutoAnswer 的 stdin/stdout。"""
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        return subprocess.Popen(command, **kwargs)
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("启动 Microsoft Edge 失败: %s", exc)
        return None


def ensure_chatgpt_browser(
    cdp_url: str,
    chat_url: str = DEFAULT_CHATGPT_URL,
    *,
    auto_launch: bool = True,
    wait_seconds: float = 15.0,
    profile_dir: Optional[str] = None,
) -> bool:
    """确保网页调试 Edge 可用；需要时自动启动它。

    只负责启动浏览器和打开聊天页，不代替用户登录 ChatGPT / DeepSeek。
    """
    if cdp_is_available(cdp_url):
        logger.debug("网页调试端口已可用")
        return True
    if not auto_launch:
        logger.info("网页调试端口未打开，且已关闭自动启动 Edge")
        return False

    port = _cdp_port(cdp_url)
    if port is None:
        logger.warning(
            "CHATGPT_WEB_CDP_URL 不是本机调试地址，无法自动启动 Edge: %s",
            cdp_url,
        )
        return False

    edge_path = find_edge_executable()
    if not edge_path:
        logger.warning(
            "未找到 Microsoft Edge，无法自动启动网页调试浏览器；"
            "ChatGPT / DeepSeek 网页模式需要该浏览器"
        )
        return False

    target_profile = profile_dir or _default_profile_dir()
    try:
        os.makedirs(target_profile, exist_ok=True)
    except OSError as exc:
        logger.warning("无法创建 ChatGPT Debug 浏览器用户目录: %s", exc)
        return False

    command = build_edge_command(
        edge_path=edge_path,
        port=port,
        profile_dir=target_profile,
        chat_url=chat_url,
    )
    logger.info(
        "正在启动网页调试 Edge（端口 %s）。"
        "首次使用请在窗口中登录 ChatGPT（DeepSeek 会在独立窗口打开）。",
        port,
    )
    process = _launch_edge(command)
    if process is None:
        return False

    deadline = time.monotonic() + max(3.0, float(wait_seconds))
    while time.monotonic() < deadline:
        time.sleep(_POLL_INTERVAL)
        if cdp_is_available(cdp_url):
            logger.info("网页调试 Edge 已就绪")
            return True

    logger.warning(
        "等待网页调试 Edge 就绪超时。请确认没有另一个 Edge 正在使用同一"
        " 用户目录（%s）以非调试模式运行；如已打开，请关闭它后重新启动程序"
        "或 start_chatgpt_browser.bat。",
        target_profile,
    )
    return False
