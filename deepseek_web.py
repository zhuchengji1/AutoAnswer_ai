"""使用外部 Microsoft Edge 中的 DeepSeek 网页版答题。"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import time
import urllib.error
import urllib.parse
from typing import Any, Dict, List, Optional

from browser_cdp import CDPError, CDPWebSocket, http_json

logger = logging.getLogger(__name__)

DEEPSEEK_URL = "https://chat.deepseek.com/"
_SESSION_PATH_RE = re.compile(r"^/a/chat/s/[^/]+/?$", re.I)
_AUTH_PATH_RE = re.compile(
    r"^/(?:sign_in|sign_up|login|forgot_password|mobile_verification)(?:/|$)",
    re.I,
)
_KNOWN_ERRORS = (
    "服务器繁忙，请稍后再试",
    "服务器繁忙",
    "当前服务繁忙",
    "服务不可用",
    "网络异常",
    "消息未能发送",
    "请完成人机验证后继续",
    "请完成验证后继续",
    "消息数量达到上限",
    "消息数量已达上限",
    "请求过于频繁",
)


class DeepSeekWebError(RuntimeError):
    """DeepSeek 网页操作失败。"""


class DeepSeekWebLoginRequired(DeepSeekWebError):
    """调试浏览器中的 DeepSeek 网页尚未登录。"""


class DeepSeekWebVerificationRequired(DeepSeekWebError):
    """DeepSeek 网页要求人机验证或被访问拦截。"""


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _host_is_deepseek(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host == "chat.deepseek.com" or host.endswith(".deepseek.com")


def _target_url(target: Dict) -> str:
    return str(target.get("url") or "")


_DEEPSEEK_STATE_JS = r"""
(opts) => {
  const clean = (value) => (value || "").replace(/\s+/g, " ").trim();
  const visible = (el) => {
    if (!(el instanceof HTMLElement)) return false;
    if (el.closest('[hidden], [aria-hidden="true"], [inert]')) return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === "none" || style.visibility === "hidden") {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const url = window.location.href || "";
  const path = window.location.pathname || "/";
  const title = document.title || "";
  const body = document.body || null;
  const bodyText = body ? (body.innerText || "") : "";
  const bodyHead = bodyText.slice(0, 1000);

  const authPath = /^\/(sign_in|sign_up|login|forgot_password|mobile_verification)(\/|$)/i.test(path);
  const blocked = /(?:^|\n)\s*403 ERROR|Access Denied|Request blocked|The request could not be satisfied/i.test(bodyHead)
    || /^\s*403 ERROR|Access Denied/i.test(title);
  const challenge = /Just a moment|请稍候|Attention Required|Cloudflare|验证您是人类|安全验证|人机验证/i.test(
    title + "\n" + bodyHead
  );

  const composerSelectors = [
    'textarea[placeholder*="DeepSeek"]',
    'textarea[name="user query"]',
    'textarea[placeholder*="发送消息"]',
    'textarea[placeholder*="Message"]',
    '.ds-textarea textarea',
    'textarea[data-testid="chat-input"]',
    'textarea',
    '[contenteditable="true"][role="textbox"]',
    '.ds-textarea [contenteditable="true"]',
  ];
  let composer = null;
  for (const selector of composerSelectors) {
    const matches = Array.from(document.querySelectorAll(selector));
    composer = matches.find(visible) || null;
    if (composer) break;
  }
  const composerFound = !!composer;
  if (opts.focus && composer) {
    try { composer.focus(); } catch (error) {}
  }
  const composerText = composer
    ? ((composer.tagName === "TEXTAREA" || composer.tagName === "INPUT")
      ? composer.value
      : (composer.innerText || ""))
    : "";

  let composerRoot = null;
  if (composer) {
    composerRoot = composer.closest("form");
    if (!composerRoot) {
      let node = composer.parentElement;
      for (let i = 0; i < 8 && node; i++) {
        if (node.querySelector('input[type="file"]')) {
          composerRoot = node;
          break;
        }
        node = node.parentElement;
      }
    }
    if (!composerRoot) composerRoot = composer.parentElement;
  }

  const fileAttr = "data-autoanswer-file-input";
  if (opts.markFileInput) {
    document.querySelectorAll("[" + fileAttr + "]").forEach(
      (el) => el.removeAttribute(fileAttr)
    );
  }
  let fileInputFound = false;
  if (opts.markFileInput) {
    const scored = Array.from(document.querySelectorAll('input[type="file"]'))
      .map((el) => {
        const accept = (el.getAttribute("accept") || "").toLowerCase();
        const imageOk = !accept || /image|png|jpe?g|webp|gif|bmp/i.test(accept);
        let score = 0;
        if (composerRoot && composerRoot.contains(el)) score += 100;
        if (el.multiple) score += 25;
        if (/image|png|jpe?g|webp|gif|bmp/i.test(accept)) score += 15;
        if (!accept) score += 5;
        if (!imageOk) score -= 100;
        if (el.closest('[role="dialog"]')) score -= 80;
        if (el.disabled) score -= 100;
        const hint = (
          (el.id || "") + " " + (el.name || "") + " " + (el.className || "")
        ).toLowerCase();
        if (/file|upload|image|attach/.test(hint)) score += 5;
        return {el, score};
      })
      .filter((item) => item.score > 0)
      .sort((a, b) => b.score - a.score);
    if (scored.length) {
      scored[0].el.setAttribute(fileAttr, "1");
      fileInputFound = true;
    }
  }
  const markedFileInput = document.querySelector(
    "[" + fileAttr + '="1"]'
  );
  const imageInputFileCount = markedFileInput && markedFileInput.files
    ? markedFileInput.files.length : 0;

  const messages = Array.from(document.querySelectorAll(".ds-message"));
  const messageCount = messages.length;
  const assistantNodes = Array.from(
    document.querySelectorAll(".ds-assistant-message-main-content")
  );
  const assistantCount = assistantNodes.length;
  const lastAssistant = assistantNodes.length
    ? assistantNodes[assistantNodes.length - 1] : null;
  const assistantText = lastAssistant
    ? (lastAssistant.innerText || lastAssistant.textContent || "")
    : "";

  let generating = false;
  const stopPattern = /^(停止|停止生成|Stop|Stop generating)$/i;
  const stopCandidates = Array.from(
    document.querySelectorAll(
      'button, [role="button"], .ds-button, div[class*="ds-button"]'
    )
  );
  for (const el of stopCandidates) {
    if (!visible(el) || el.disabled) continue;
    const labels = [
      clean(el.innerText || el.textContent || ""),
      clean(el.getAttribute("aria-label") || ""),
      clean(el.getAttribute("title") || ""),
    ];
    if (labels.some((value) => value && stopPattern.test(value))) {
      generating = true;
      break;
    }
  }

  let uploadPreviewCount = 0;
  let attachmentCount = 0;
  let uploadNameSeen = false;
  let uploadInputFileSeen = false;
  let uploading = false;
  if (composerRoot) {
    uploadPreviewCount = Array.from(
      composerRoot.querySelectorAll("img, canvas, video")
    ).filter(visible).length;
    const chipCount = Array.from(
      composerRoot.querySelectorAll(
        '[class*="file-item"], [class*="upload-preview"], '
        + '[class*="attachment"], [class*="preview"]'
      )
    ).filter(visible).length;
    attachmentCount = uploadPreviewCount + chipCount;
    const uploadText = composerRoot.innerText || composerRoot.textContent || "";
    uploading = /上传中|正在上传|解析中|文件解析中|正在解析|Uploading|Parsing/i.test(
      uploadText
    );
  }
  if (opts.uploadName) {
    const labels = Array.from(
      document.querySelectorAll("[aria-label], [title], [alt]")
    ).map((el) => (
      (el.getAttribute("aria-label") || "") + " "
      + (el.getAttribute("title") || "") + " "
      + (el.getAttribute("alt") || "")
    )).join(" ");
    const haystack = bodyText + " " + labels;
    uploadNameSeen = haystack.includes(String(opts.uploadName));
  }
  if (opts.uploadName) {
    uploadInputFileSeen = imageInputFileCount > 0;
  }

  let sendReady = false;
  let sendFound = false;
  let sendPoint = null;
  if (composerRoot) {
    const candidates = Array.from(
      composerRoot.querySelectorAll(
        'button, [role="button"], .ds-button, div[class*="ds-button"]'
      )
    ).filter(visible);
    const primary = candidates.filter(
      (el) => /ds-button--primary/i.test(el.className || "")
    );
    const labeled = candidates.filter((el) => {
      const label = [
        clean(el.innerText || el.textContent || ""),
        clean(el.getAttribute("aria-label") || ""),
        clean(el.getAttribute("title") || ""),
      ].join(" ");
      return /发送|Send/i.test(label);
    });
    const send = primary.length
      ? primary[primary.length - 1]
      : (labeled.length ? labeled[labeled.length - 1] : null);
    if (send) {
      sendFound = true;
      sendReady = !send.disabled
        && send.getAttribute("aria-disabled") !== "true"
        && !/disabled/i.test(send.className || "");
      const rect = send.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        sendPoint = {
          x: rect.left + rect.width / 2,
          y: rect.top + rect.height / 2,
        };
      }
    }
  }

  const autoAnswerDraft = /autoanswer_screenshot_[A-Za-z0-9_]+\.png/i.test(
    bodyText
  ) || /(?:你是答题助手|你是学习辅助答疑助手|你是产品案例分析与AI协作助手|你是严格的产品评审会评委|请回答我上传的截图中的题目|请只回答第)/.test(
    composerText
  );

  const authRequired = authPath
    || (!composerFound
      && /登录|注册|验证码|手机号|密码|Log in|Sign in|扫码/i.test(bodyHead));
  const isFresh = composerFound
    && messageCount === 0
    && (path === "/" || path === "/new");
  const assistantError = _errorText(assistantText);
  const challengeDetected = (blocked || challenge);
  const loginRequired = authRequired && !composerFound;

  return {
    url,
    path,
    title,
    composerFound,
    composerText: clean(composerText),
    messageCount,
    assistantCount,
    assistantText,
    fileInputFound,
    uploadInputFileSeen,
    uploadPreviewCount,
    attachmentCount,
    uploadNameSeen,
    uploading,
    generating,
    sendFound,
    sendReady,
    sendPoint,
    pageHidden: document.visibilityState === "hidden" || !!document.hidden,
    isFresh,
    autoAnswerDraft,
    loginRequired,
    authRequired,
    blocked,
    challenge: challengeDetected,
    assistantError,
  };

  function _errorText(text) {
    const value = clean(text);
    if (!value) return false;
    return /服务器繁忙|当前服务繁忙|服务不可用|网络异常|消息未能发送|请稍后再试|消息数量达到上限|消息数量已达上限|请求过于频繁|请完成人机验证后继续|请完成验证后继续/i.test(value);
  }
}
"""


_DEEPSEEK_NEW_CHAT_JS = r"""
(function () {
  const clean = (value) => (value || "").replace(/\s+/g, " ").trim();
  const visible = (el) => {
    if (!(el instanceof HTMLElement)) return false;
    if (el.closest('[hidden], [aria-hidden="true"], [inert]')) return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === "none" || style.visibility === "hidden") {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };
  const labels = /^(?:开启新对话|開啟新對話|新建对话|New chat)(?:\s*(?:⌘|Ctrl)\s*\+?\s*J)?\s*$/i;
  const candidates = Array.from(
    document.querySelectorAll('button, [role="button"], .ds-button, div[class*="ds-button"], a')
  ).filter(visible);
  for (const el of candidates) {
    if (el.disabled || el.getAttribute("aria-disabled") === "true") continue;
    if (el.tagName === "A" && /\/a\/chat\/s\//i.test(el.getAttribute("href") || "")) {
      continue;
    }
    if (el.closest('[role="dialog"]')) continue;
    const texts = [
      clean(el.innerText || el.textContent || ""),
      clean(el.getAttribute("aria-label") || ""),
      clean(el.getAttribute("title") || ""),
    ];
    if (texts.some((value) => value && labels.test(value))) {
      el.click();
      return {clicked: true, label: texts.find((value) => value && labels.test(value))};
    }
  }
  return {clicked: false};
})()
"""


class DeepSeekWebClient:
    """通过 CDP 驱动调试浏览器中的 DeepSeek 网页。"""

    def __init__(
        self,
        cdp_url: str = "http://127.0.0.1:9222",
        chat_url: str = DEEPSEEK_URL,
        timeout: float = 120.0,
        new_chat_per_session: bool = True,
        cdp_timeout: float = 3.0,
        page_ready_timeout: float = 30.0,
        poll_interval: float = 0.5,
    ):
        self.cdp_url = (cdp_url or "http://127.0.0.1:9222").rstrip("/")
        self.chat_url = chat_url or DEEPSEEK_URL
        self.timeout = max(1.0, float(timeout))
        self.new_chat_per_session = bool(new_chat_per_session)
        self.cdp_timeout = max(0.5, float(cdp_timeout))
        self.page_ready_timeout = max(3.0, float(page_ready_timeout))
        self.poll_interval = max(0.2, float(poll_interval))

        self._target_id: Optional[str] = None
        self._conversation_url: Optional[str] = None
        self._session_chat_ready = False

    # ------------------------------------------------------------------
    # CDP 连接与页面
    # ------------------------------------------------------------------
    def _http_json(self, path: str, method: str = "GET") -> Any:
        try:
            return http_json(
                self.cdp_url, path, timeout=self.cdp_timeout, method=method
            )
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            raise DeepSeekWebError(
                f"无法连接调试浏览器（{self.cdp_url}）。"
                "请先启动 start_chatgpt_browser.bat 或 start.bat，"
                "并保持 Edge 调试窗口打开。"
            ) from exc
        except (ValueError, OSError, CDPError) as exc:
            raise DeepSeekWebError(
                f"读取调试浏览器信息失败（{self.cdp_url}）：{exc}"
            ) from exc

    @staticmethod
    def _page_targets(targets: Any) -> List[Dict]:
        if not isinstance(targets, list):
            return []
        return [
            target for target in targets
            if target.get("type") == "page"
            and target.get("webSocketDebuggerUrl")
        ]

    def _open_new_window(self) -> Optional[str]:
        """在调试 Edge 中为 DeepSeek 单独打开一个窗口。

        两个网页各自占一个调试窗口的当前活动标签页，避免在同一窗口里
        切换标签导致后台标签无法接收鼠标/键盘输入。只打开窗口，不操作
        用户已有网页。
        """
        target_id = None
        try:
            version = self._http_json("/json/version")
            browser_ws = (
                version.get("webSocketDebuggerUrl")
                if isinstance(version, dict) else None
            )
            if browser_ws:
                browser = CDPWebSocket(browser_ws, self.cdp_timeout)
                try:
                    result = browser.call(
                        "Target.createTarget",
                        {"url": self.chat_url, "newWindow": True},
                        timeout=max(10.0, self.cdp_timeout),
                    )
                    target_id = str(result.get("targetId") or "") or None
                finally:
                    browser.close()
        except Exception as exc:  # pylint: disable=broad-except
            logger.debug("在调试 Edge 新窗口打开 DeepSeek 失败: %s", exc)
            target_id = None
        if target_id:
            logger.info("已在调试 Edge 新窗口打开 DeepSeek 网页")
            return target_id
        return None

    def _find_target(self) -> Dict:
        targets = self._page_targets(self._http_json("/json/list"))
        if self._target_id:
            for target in targets:
                if str(target.get("id") or "") == self._target_id:
                    return target
            self._target_id = None
        pages = [
            target for target in targets
            if _host_is_deepseek(_target_url(target))
        ]
        if pages:
            return pages[0]

        opened_id = self._open_new_window()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            targets = self._page_targets(self._http_json("/json/list"))
            if opened_id:
                for target in targets:
                    if str(target.get("id") or "") == opened_id:
                        return target
            pages = [
                target for target in targets
                if _host_is_deepseek(_target_url(target))
            ]
            if pages:
                return pages[0]
            time.sleep(0.25)

        # 新窗口方式失败时退回普通新标签页；用户可手动把它拖成独立窗口。
        encoded = urllib.parse.quote(self.chat_url, safe=":/?&=%")
        try:
            opened = self._http_json(f"/json/new?{encoded}", method="PUT")
        except DeepSeekWebError:
            opened = None
        if isinstance(opened, dict) and opened.get("webSocketDebuggerUrl"):
            logger.info("已在调试浏览器中打开 DeepSeek 网页")
            return opened
        raise DeepSeekWebError(
            "调试浏览器中没有 DeepSeek 网页，且自动打开窗口失败。"
            "请手动在独立窗口中打开 https://chat.deepseek.com/ 后重试。"
        )

    def ensure_tab(self) -> bool:
        """确保调试浏览器中存在 DeepSeek 独立窗口，便于用户登录。"""
        try:
            target = self._find_target()
            self._target_id = str(target.get("id") or "") or None
            conn = self._open_connection()
            try:
                state = self._state(conn)
            finally:
                conn.close()
            if state.get("pageHidden"):
                logger.info(
                    "DeepSeek 页面目前在后台标签页，改为打开独立调试窗口"
                )
                opened_id = self._open_new_window()
                if opened_id:
                    self._target_id = opened_id
            return True
        except Exception as exc:  # pylint: disable=broad-except
            logger.info("尚未打开 DeepSeek 网页窗口：%s", exc)
            return False

    def _open_connection(self) -> CDPWebSocket:
        try:
            target = self._find_target()
        except DeepSeekWebError:
            raise
        except Exception as exc:  # pylint: disable=broad-except
            raise DeepSeekWebError(f"查找 DeepSeek 网页失败：{exc}") from exc
        self._target_id = str(target.get("id") or "") or None
        try:
            return CDPWebSocket(target["webSocketDebuggerUrl"], self.cdp_timeout)
        except Exception as exc:  # pylint: disable=broad-except
            raise DeepSeekWebError(
                f"连接 DeepSeek 网页失败：{exc}。请确认调试浏览器仍在运行。"
            ) from exc

    def _eval(self, conn: CDPWebSocket, expression: str,
              timeout: Optional[float] = None) -> Any:
        result = conn.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "userGesture": True,
            },
            timeout=timeout or max(5.0, self.cdp_timeout),
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            description = (
                (details.get("exception") or {}).get("description")
                or details.get("text")
                or "无法执行页面脚本"
            )
            raise DeepSeekWebError(f"DeepSeek 页面脚本异常：{description}")
        return result.get("result", {}).get("value")

    def _state(self, conn: CDPWebSocket, focus: bool = False,
               upload_name: Optional[str] = None,
               mark_file_input: bool = False) -> Dict:
        options: Dict[str, Any] = {
            "markFileInput": bool(mark_file_input),
            "uploadName": upload_name or "",
        }
        if focus:
            options["focus"] = True
        expression = (
            f"({_DEEPSEEK_STATE_JS})({json.dumps(options, ensure_ascii=False)})"
        )
        value = self._eval(conn, expression)
        return value if isinstance(value, dict) else {}

    def _check_page_failures(self, state: Dict) -> None:
        if state.get("challenge"):
            if state.get("loginRequired"):
                raise DeepSeekWebLoginRequired(
                    "DeepSeek 网页尚未登录。请先在调试 Edge 中打开 "
                    "https://chat.deepseek.com/ 并登录 DeepSeek 网页，"
                    "然后重新开始扫描。"
                )
            raise DeepSeekWebVerificationRequired(
                "DeepSeek 网页要求人机验证或访问被拦截。请先在调试 Edge "
                "中手动打开并完成验证；程序不会绕过验证。"
            )
        if state.get("loginRequired") or state.get("authRequired"):
            raise DeepSeekWebLoginRequired(
                "DeepSeek 网页尚未登录。请先在调试 Edge 中打开 "
                "https://chat.deepseek.com/ 并登录 DeepSeek 网页，"
                "然后重新开始扫描。"
            )

    def _navigate(self, conn: CDPWebSocket, url: str) -> None:
        try:
            result = conn.call(
                "Page.navigate", {"url": url},
                timeout=max(5.0, self.cdp_timeout),
            )
        except CDPError as exc:
            raise DeepSeekWebError(f"打开 DeepSeek 页面失败：{exc}") from exc
        if result.get("errorText"):
            raise DeepSeekWebError(
                f"打开 DeepSeek 页面失败：{result['errorText']}"
            )

    def _ensure_chat_page(self, conn: CDPWebSocket) -> Dict:
        deadline = time.monotonic() + min(10.0, self.page_ready_timeout)
        while time.monotonic() < deadline:
            try:
                state = self._state(conn)
            except (DeepSeekWebLoginRequired, DeepSeekWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                time.sleep(self.poll_interval)
                continue
            if not state:
                time.sleep(self.poll_interval)
                continue
            self._check_page_failures(state)
            url = str(state.get("url") or "")
            if _host_is_deepseek(url):
                return state
            if url:
                self._navigate(conn, self.chat_url)
                return {}
            time.sleep(self.poll_interval)
        return {}

    def _click_new_chat(self, conn: CDPWebSocket) -> Dict:
        try:
            result = self._eval(conn, _DEEPSEEK_NEW_CHAT_JS)
        except Exception:  # pylint: disable=broad-except
            return {"clicked": False}
        return result if isinstance(result, dict) else {"clicked": False}

    def _wait_for_ready(self, conn: CDPWebSocket) -> Dict:
        deadline = time.monotonic() + self.page_ready_timeout
        last_state: Dict = {}
        while time.monotonic() < deadline:
            try:
                state = self._state(conn)
            except (DeepSeekWebLoginRequired, DeepSeekWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                time.sleep(self.poll_interval)
                continue
            if not state:
                time.sleep(self.poll_interval)
                continue
            last_state = state
            self._check_page_failures(state)
            if state.get("composerFound"):
                return state
            time.sleep(self.poll_interval)
        raise DeepSeekWebError(
            "找不到 DeepSeek 聊天输入框：可能未登录、页面仍在加载、"
            "人机验证尚未完成或页面已改版。"
        )

    @staticmethod
    def _route_path(url: str) -> str:
        try:
            return urllib.parse.urlparse(url).path or "/"
        except ValueError:
            return ""

    @classmethod
    def _conversation_path(cls, url: str) -> str:
        path = cls._route_path(url or "")
        return path if _SESSION_PATH_RE.match(path) else ""

    @staticmethod
    def _has_unsent_content(state: Dict) -> bool:
        return bool(
            str(state.get("composerText") or "").strip()
            or state.get("attachmentCount")
        )

    def _remember_current_conversation(self, state: Dict) -> None:
        if self._conversation_url:
            return
        url = str(state.get("url") or "")
        if _host_is_deepseek(url) and self._conversation_path(url):
            self._conversation_url = url

    def _wait_for_conversation(
        self, conn: CDPWebSocket, target_url: str
    ) -> Dict:
        saved_path = self._conversation_path(target_url)
        deadline = time.monotonic() + min(self.page_ready_timeout, 12.0)
        while True:
            state = self._wait_for_ready(conn)
            current_path = self._conversation_path(
                str(state.get("url") or "")
            )
            if current_path and current_path == saved_path:
                return state
            if time.monotonic() >= deadline:
                raise DeepSeekWebError(
                    "未能返回本次启动固定使用的 DeepSeek 对话。"
                )
            time.sleep(self.poll_interval)

    def _prepare_new_chat(self, conn: CDPWebSocket, current: Dict) -> Dict:
        self._check_page_failures(current)
        if current.get("generating"):
            raise DeepSeekWebError(
                "DeepSeek 上一条回复还在生成，暂时不能发送新问题。"
                "已跳过本次网页调用。"
            )
        if self._has_unsent_content(current) and not current.get("autoAnswerDraft"):
            raise DeepSeekWebError(
                "DeepSeek 输入框里已有未发送的草稿或附件；为避免丢失你的内容，"
                "本次不会自动打开新对话。请先发送或清空草稿。"
            )
        if current.get("isFresh"):
            return current

        clicked = self._click_new_chat(conn)
        if clicked.get("clicked"):
            logger.info(
                "已点击 DeepSeek 新对话：%s", clicked.get("label")
            )
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            try:
                state = self._state(conn)
            except (DeepSeekWebLoginRequired, DeepSeekWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not state:
                continue
            self._check_page_failures(state)
            if state.get("isFresh"):
                return state

        self._navigate(conn, self.chat_url)
        state = self._wait_for_ready(conn)
        if state.get("isFresh"):
            return state
        clicked = self._click_new_chat(conn)
        if clicked.get("clicked"):
            logger.info(
                "已点击 DeepSeek 新对话：%s", clicked.get("label")
            )
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            try:
                state = self._state(conn)
            except (DeepSeekWebLoginRequired, DeepSeekWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not state:
                continue
            self._check_page_failures(state)
            if state.get("isFresh"):
                return state
        raise DeepSeekWebError(
            "无法开启新的 DeepSeek 对话（页面自动恢复了旧对话）。"
            "请先在调试 Edge 的 DeepSeek 页面点“开启新对话”后重试。"
        )

    def _prepare_session_reuse(
        self, conn: CDPWebSocket, current: Dict
    ) -> Dict:
        self._check_page_failures(current)
        state = current
        if state.get("generating"):
            raise DeepSeekWebError(
                "DeepSeek 上一条回复还在生成，暂时不能发送新问题。"
                "已跳过本次网页调用。"
            )

        current_url = str(state.get("url") or "")
        if self._conversation_url and _host_is_deepseek(current_url):
            saved_path = self._conversation_path(self._conversation_url)
            current_path = self._conversation_path(current_url)
            if saved_path and current_path != saved_path:
                logger.info(
                    "DeepSeek 页面已切换到其他对话，返回本次固定对话"
                )
                self._navigate(conn, self._conversation_url)
                state = self._wait_for_conversation(
                    conn, self._conversation_url
                )
                self._check_page_failures(state)

        self._remember_current_conversation(state)
        if self._has_unsent_content(state):
            if not state.get("autoAnswerDraft"):
                raise DeepSeekWebError(
                    "DeepSeek 输入框里已有未发送的草稿或附件；为避免丢失内容，"
                    "本次不会自动发送。请先发送或清空草稿。"
                )
            logger.info(
                "检测到上次自动生成但未发送的草稿，重新加载 DeepSeek 对话"
            )
            target_url = self._conversation_url or str(state.get("url") or "")
            if target_url and _host_is_deepseek(target_url):
                self._navigate(conn, target_url)
                state = self._wait_for_ready(conn)
                self._check_page_failures(state)
            if self._has_unsent_content(state):
                logger.info(
                    "重新加载后 DeepSeek 自动草稿仍在，打开新对话清理"
                )
                state = self._prepare_new_chat(conn, state)
                self._conversation_url = None

        self._ensure_can_send(state)
        return state

    def _ensure_can_send(self, state: Dict) -> None:
        self._check_page_failures(state)
        if state.get("pageHidden"):
            raise DeepSeekWebError(
                "DeepSeek 页面不在独立窗口的活动标签页中（被切换到后台或"
                "窗口被最小化）。请保持 DeepSeek 独立窗口打开且其标签页"
                "处于活动状态。"
            )
        if not state.get("composerFound"):
            raise DeepSeekWebError("找不到 DeepSeek 聊天输入框。")
        if state.get("generating"):
            raise DeepSeekWebError(
                "DeepSeek 上一条回复还在生成，暂时不能发送新问题。"
            )
        if self._has_unsent_content(state):
            raise DeepSeekWebError(
                "DeepSeek 输入框里已有未发送的草稿或附件，为避免覆盖你的"
                "内容，本次不自动发送。"
            )

    def _click_point(self, conn: CDPWebSocket, point: Dict) -> None:
        try:
            x = float(point["x"])
            y = float(point["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DeepSeekWebError("DeepSeek 发送按钮坐标无效") from exc
        try:
            conn.call(
                "Input.dispatchMouseEvent",
                {"type": "mouseMoved", "x": x, "y": y},
                timeout=max(5.0, self.cdp_timeout),
            )
            conn.call(
                "Input.dispatchMouseEvent",
                {
                    "type": "mousePressed",
                    "x": x,
                    "y": y,
                    "button": "left",
                    "buttons": 1,
                    "clickCount": 1,
                },
                timeout=max(5.0, self.cdp_timeout),
            )
            conn.call(
                "Input.dispatchMouseEvent",
                {
                    "type": "mouseReleased",
                    "x": x,
                    "y": y,
                    "button": "left",
                    "buttons": 0,
                    "clickCount": 1,
                },
                timeout=max(5.0, self.cdp_timeout),
            )
        except (CDPError, TimeoutError, socket.timeout) as exc:
            raise DeepSeekWebError(
                f"点击 DeepSeek 发送按钮失败：{exc}"
            ) from exc

    def _press_enter(self, conn: CDPWebSocket) -> None:
        base = {
            "key": "Enter",
            "code": "Enter",
            "windowsVirtualKeyCode": 13,
            "nativeVirtualKeyCode": 13,
        }
        try:
            conn.call(
                "Input.dispatchKeyEvent",
                {
                    **base,
                    "type": "keyDown",
                    "text": "\r",
                    "unmodifiedText": "\r",
                },
                timeout=max(5.0, self.cdp_timeout),
            )
            conn.call(
                "Input.dispatchKeyEvent",
                {**base, "type": "keyUp"},
                timeout=max(5.0, self.cdp_timeout),
            )
        except (CDPError, TimeoutError, socket.timeout) as exc:
            raise DeepSeekWebError(
                f"向 DeepSeek 发送回车键失败：{exc}"
            ) from exc

    def _upload_image(
        self, conn: CDPWebSocket, image_path: str, baseline_state: Dict
    ) -> Dict:
        path = os.path.abspath(image_path)
        if not os.path.isfile(path):
            raise DeepSeekWebError(f"截图文件不存在，无法上传：{image_path}")

        state = None
        input_deadline = time.monotonic() + 10.0
        while time.monotonic() < input_deadline:
            try:
                state = self._state(conn, mark_file_input=True)
            except (DeepSeekWebLoginRequired, DeepSeekWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                state = None
            if state:
                self._check_page_failures(state)
                if state.get("fileInputFound"):
                    break
            time.sleep(self.poll_interval)
        if not state or not state.get("fileInputFound"):
            raise DeepSeekWebError(
                "找不到 DeepSeek 图片上传输入框（input[type=file]）。"
                "页面可能未登录、仍在加载或已改版。"
            )

        expression = (
            "document.querySelector('[data-autoanswer-file-input=\"1\"]')"
        )
        try:
            result = conn.call(
                "Runtime.evaluate",
                {
                    "expression": expression,
                    "returnByValue": False,
                    "userGesture": True,
                },
                timeout=max(5.0, self.cdp_timeout),
            )
        except (CDPError, TimeoutError, socket.timeout) as exc:
            raise DeepSeekWebError(
                f"定位 DeepSeek 图片上传输入框失败：{exc}"
            ) from exc
        object_id = result.get("result", {}).get("objectId")
        if not object_id:
            raise DeepSeekWebError("DeepSeek 图片上传输入框已失效。")

        try:
            conn.call(
                "DOM.setFileInputFiles",
                {"files": [path], "objectId": object_id},
                timeout=max(10.0, self.cdp_timeout),
            )
        except (CDPError, TimeoutError, socket.timeout) as exc:
            raise DeepSeekWebError(
                f"向 DeepSeek 选择截图文件失败：{exc}"
            ) from exc

        basename = os.path.basename(path)
        baseline_preview = int(baseline_state.get("uploadPreviewCount") or 0)
        upload_deadline = time.monotonic() + 30.0
        while time.monotonic() < upload_deadline:
            time.sleep(self.poll_interval)
            try:
                state = self._state(conn, upload_name=basename)
            except (DeepSeekWebLoginRequired, DeepSeekWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not state:
                continue
            self._check_page_failures(state)
            if state.get("generating"):
                raise DeepSeekWebError(
                    "DeepSeek 在截图上传期间意外开始生成回复。"
                )
            uploading = bool(state.get("uploading"))
            preview = int(state.get("uploadPreviewCount") or 0)
            if (
                (state.get("uploadNameSeen") or preview > baseline_preview)
                and not uploading
            ):
                logger.info("DeepSeek 截图上传已确认（%s）", basename)
                return state
        raise DeepSeekWebError(
            "截图上传到 DeepSeek 未确认（可能上传失败、文件处理超时或页面改版）。"
        )

    def _submit_and_wait(
        self, conn: CDPWebSocket, prompt: str,
        initial_state: Optional[Dict] = None,
        image_path: Optional[str] = None,
    ) -> str:
        state = initial_state or self._wait_for_ready(conn)
        self._ensure_can_send(state)
        if image_path:
            state = self._upload_image(conn, image_path, state)

        self._state(conn, focus=True)
        try:
            conn.call(
                "Input.insertText", {"text": prompt},
                timeout=max(10.0, self.cdp_timeout),
            )
        except (CDPError, TimeoutError, socket.timeout) as exc:
            raise DeepSeekWebError(
                f"向 DeepSeek 输入框写入问题失败：{exc}"
            ) from exc

        expected = _normalize_ws(prompt)
        deadline = time.monotonic() + 12.0
        ready_state: Optional[Dict] = None
        while time.monotonic() < deadline:
            state = self._state(conn)
            if state:
                self._check_page_failures(state)
                if state.get("generating"):
                    raise DeepSeekWebError(
                        "DeepSeek 在输入问题后意外开始生成回复。"
                    )
                actual = _normalize_ws(str(state.get("composerText") or ""))
                if actual == expected:
                    ready_state = state
                    break
            time.sleep(self.poll_interval)
        if ready_state is None:
            raise DeepSeekWebError(
                "无法确认 DeepSeek 输入框内容（可能页面改版或输入未生效）。"
            )

        baseline = ready_state
        baseline_messages = int(baseline.get("messageCount") or 0)
        baseline_assistants = int(baseline.get("assistantCount") or 0)

        if (
            ready_state.get("sendFound")
            and ready_state.get("sendReady")
            and ready_state.get("sendPoint")
        ):
            self._click_point(conn, ready_state["sendPoint"])
        else:
            self._state(conn, focus=True)
            self._press_enter(conn)
        submitted_at = time.monotonic()
        deadline = submitted_at + self.timeout
        accept_deadline = min(deadline, submitted_at + 20.0)
        accepted = False
        last_text = ""
        stable_since: Optional[float] = None

        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            try:
                state = self._state(conn)
            except (DeepSeekWebLoginRequired, DeepSeekWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not state:
                continue
            self._check_page_failures(state)

            if not accepted:
                message_count = int(state.get("messageCount") or 0)
                if message_count > baseline_messages:
                    accepted = True
                elif time.monotonic() >= accept_deadline:
                    raise DeepSeekWebError(
                        "未能确认 DeepSeek 已接收问题（提示词可能仍在输入框或"
                        "发送失败）。程序不会自动重发。"
                    )
                if accepted and self._conversation_url is None:
                    state_url = str(state.get("url") or "")
                    if _host_is_deepseek(state_url):
                        path = self._conversation_path(state_url)
                        if path:
                            self._conversation_url = state_url
            if not accepted:
                continue

            if self._conversation_url is None:
                state_url = str(state.get("url") or "")
                path = self._conversation_path(state_url)
                if path:
                    self._conversation_url = state_url

            assistant_count = int(state.get("assistantCount") or 0)
            if assistant_count <= baseline_assistants:
                continue
            reply_text = str(state.get("assistantText") or "")
            if not reply_text:
                continue
            if state.get("assistantError"):
                raise DeepSeekWebError(
                    "DeepSeek 网页返回错误：" + reply_text[:120]
                )

            generating = bool(state.get("generating"))
            now = time.monotonic()
            if reply_text != last_text or stable_since is None:
                last_text = reply_text
                stable_since = now
            required_stable = 2.5
            if not generating and now - stable_since >= required_stable:
                logger.info("DeepSeek 网页回复完成（%d字）", len(reply_text))
                return reply_text

        if accepted:
            raise DeepSeekWebError(
                f"等待 DeepSeek 回复超时（{self.timeout:.0f}秒）。"
            )
        raise DeepSeekWebError(
            "等待 DeepSeek 接收问题时超时。提示词可能已经出现在对话中，"
            "程序不会自动重发。"
        )

    def ask(self, prompt: str, timeout: Optional[float] = None,
            image_path: Optional[str] = None) -> str:
        """向 DeepSeek 网页发送消息（可同时上传截图）并返回回复文本。"""
        prompt = str(prompt or "").strip()
        if not prompt:
            raise DeepSeekWebError("提示词为空")
        if image_path and not os.path.isfile(os.path.abspath(image_path)):
            raise DeepSeekWebError(f"截图文件不存在：{image_path}")
        if timeout is not None:
            self.timeout = max(1.0, float(timeout))

        conn = self._open_connection()
        try:
            self._ensure_chat_page(conn)
            state = self._wait_for_ready(conn)
            self._check_page_failures(state)
            if self.new_chat_per_session and not self._session_chat_ready:
                state = self._prepare_new_chat(conn, state)
                self._session_chat_ready = True
                self._conversation_url = None
                logger.info(
                    "本次运行已新建 DeepSeek 对话；后续问题将复用该对话"
                )
            else:
                if not self._session_chat_ready:
                    self._session_chat_ready = True
                    self._remember_current_conversation(state)
                state = self._prepare_session_reuse(conn, state)
            return self._submit_and_wait(
                conn, prompt, state, image_path=image_path
            )
        finally:
            conn.close()


__all__ = [
    "DEEPSEEK_URL",
    "DeepSeekWebClient",
    "DeepSeekWebError",
    "DeepSeekWebLoginRequired",
    "DeepSeekWebVerificationRequired",
]
