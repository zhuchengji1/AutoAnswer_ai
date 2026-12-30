"""使用外部 Microsoft Edge 中的 ChatGPT 网页版答题。

通过 Chrome DevTools Protocol（CDP）连接一个以调试端口启动的浏览器，
在该浏览器的 ChatGPT 独立窗口/活动标签页里发送截图或 OCR 文本并读取回答。
它不会操作被识别的题目页面，也不会绕过 ChatGPT 的登录或人机验证。
"""

import json
import logging
import os
import socket
import time
import urllib.error
import urllib.parse
from typing import Any, Dict, List, Optional

from browser_cdp import CDPError, CDPWebSocket, http_json

logger = logging.getLogger(__name__)

CHATGPT_URL = "https://chatgpt.com/"
CHATGPT_NEW_CHAT_URL = "https://chatgpt.com/new"


class ChatGPTWebError(RuntimeError):
    """ChatGPT 网页访问失败（未连接、未登录、超时或页面改版）。"""


class ChatGPTWebLoginRequired(ChatGPTWebError):
    """调试浏览器里的 ChatGPT 尚未登录。"""


class ChatGPTWebVerificationRequired(ChatGPTWebError):
    """ChatGPT/Cloudflare 要求人工完成验证。"""


class ChatGPTConversationUnavailable(ChatGPTWebError):
    """指定的 ChatGPT 对话无法打开或激活（可回退到新建对话）。"""


class ChatGPTWebSubmissionUnconfirmed(ChatGPTWebError):
    """消息可能已经发出，但无法确认接收/回复；禁止自动重发以免重复提问。"""

    no_retry = True


class ChatGPTWebPageRecoveryFailed(ChatGPTWebError):
    """页面/截图上传异常，自动重启 Edge 并换新对话后仍然失败。"""

    no_retry = True


def _normalize_ws(text: str) -> str:
    return " ".join((text or "").replace("\u00a0", " ").split())


def _message_role_ids(messages: Any, role: str) -> set:
    result = set()
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        if str(message.get("role") or "").lower() != role:
            continue
        message_id = str(message.get("id") or "").strip()
        if message_id:
            result.add(message_id)
    return result


def _last_message_for_role(messages: Any, role: str) -> Optional[Dict]:
    for message in reversed(messages or []):
        if (
            isinstance(message, dict)
            and str(message.get("role") or "").lower() == role
        ):
            return message
    return None


def _host_is_chatgpt(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in ("chatgpt.com", "www.chatgpt.com")


def _host_is_auth(url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    if host == "auth.openai.com" or host.startswith("auth."):
        return host.endswith(".openai.com")
    if host.startswith("auth0."):
        return host.endswith(".openai.com") or host.endswith(".auth0.com")
    return False


# 读取页面状态。opts.focus=True 时聚焦输入框；opts.insertText 用于原生输入失败后的兜底。
_CHATGPT_STATE_JS = r"""
(function (opts) {
  opts = opts || {};
  const clean = (value) => (value || "")
    .replace(/\u00a0/g, " ")
    .replace(/\r/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  const textOf = (el) => clean(el ? (el.innerText || el.textContent || "") : "");
  const visible = (el) => {
    if (!(el instanceof HTMLElement)) return false;
    if (el.closest('[hidden], [aria-hidden="true"], [inert]')) return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === "none" || style.visibility === "hidden"
        || parseFloat(style.opacity || "1") === 0) return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.right > 0;
  };
  const unique = (items) => Array.from(new Set(items));
  const host = (location.hostname || "").toLowerCase();
  const title = document.title || "";
  const challengeFromTitle = /just a moment|请稍候|请稍等|attention required|checking your browser|verify you are human|验证您是否是人类/i.test(title)
    || /(?:^|[?&])(?:__cf_chl|__cf_chl_tk|__cf_chl_rt_tk)=/i.test(location.search);
  const authOrigin = /(^|\.)openai\.com$/i.test(host) || host.startsWith("auth0.");
  const path = (location.pathname || "").toLowerCase();
  const authPath = path === "/auth" || path.startsWith("/auth/");

  if (!document.body) {
    return {
      url: location.href,
      title,
      challenge: challengeFromTitle,
      loginRequired: authOrigin || authPath,
      composerFound: false,
      composerText: "",
      sendReady: false,
      sendPoint: null,
      sendPresent: false,
      sendCount: 0,
      fileInputFound: false,
      imageInputFileCount: 0,
      uploadNameSeen: false,
      composerHasAttachment: false,
      composerImageCount: 0,
      attachmentChipCount: 0,
      autoAnswerDraft: false,
      generating: false,
      messages: [],
      userCount: 0,
      assistantCount: 0,
    };
  }

  const captchaVisible = Array.from(document.querySelectorAll(
    'iframe[src*="challenge"], iframe[src*="captcha"], iframe[src*="arkose"], '
    + '[class*="captcha"], [id*="captcha"]'
  )).some((el) => visible(el) && (
    el.tagName !== "IFRAME"
    || /challenge|captcha|arkose/i.test(el.getAttribute("src") || "")
  ));
  const challenge = challengeFromTitle || captchaVisible;

  const loginGateLabels = /^(?:log in|login|sign up(?: for free)?|sign in|try (?:chatgpt )?for free|登录|登入|注册|免费注册|註冊)$/i;
  const hasLoginGate = Array.from(document.querySelectorAll("a, button"))
    .some((el) => {
      if (!visible(el)) return false;
      const label = (
        (el.innerText || el.textContent || "") + " "
        + (el.getAttribute("aria-label") || "")
      ).replace(/\s+/g, " ").trim();
      return loginGateLabels.test(label);
    });
  let loginRequired = authOrigin || authPath || hasLoginGate;

  const composerSelectors = [
    'form[data-chatgpt-composer] .ProseMirror[contenteditable="true"]',
    'form[data-composer-placement="thread"] .ProseMirror[contenteditable="true"]',
    '[contenteditable="true"][role="textbox"]',
    '#prompt-textarea[contenteditable="true"]',
    '[aria-label="Chat with ChatGPT"]',
    '[aria-label="与 ChatGPT 聊天"]',
    '[placeholder="Ask anything"]',
    '[placeholder="有问题，尽管问"]',
    '#prompt-textarea',
    '[data-testid="prompt-textarea"]',
    'textarea',
  ];
  let composer = null;
  for (const selector of composerSelectors) {
    const matches = Array.from(document.querySelectorAll(selector)).filter(visible);
    if (matches.length === 1) {
      composer = matches[0];
      break;
    }
    if (matches.length > 1) {
      break;
    }
  }
  if (!composer) {
    const editables = Array.from(
      document.querySelectorAll('[contenteditable="true"]')
    ).filter(visible);
    if (editables.length) {
      composer = editables.find((el) => el.closest("main")) || editables[0];
    }
  }
  if (!composer && !loginRequired) {
    const pageLead = (
      (document.body && document.body.innerText) || ""
    ).trim().slice(0, 500);
    if (
      /^(?:log in|sign up|登录|登入|注册|註冊)/i.test(pageLead)
      || /welcome to chatgpt/i.test(pageLead)
    ) {
      loginRequired = true;
    }
  }

  const composerText = composer
    ? clean(composer.isContentEditable
      ? (composer.innerText || composer.textContent || "")
      : (composer.value || composer.innerText || composer.textContent || ""))
    : "";

  if (opts.focus && composer) {
    try {
      composer.focus();
      if (composer.isContentEditable) {
        const range = document.createRange();
        range.selectNodeContents(composer);
        range.collapse(false);
        const selection = window.getSelection();
        if (selection) {
          selection.removeAllRanges();
          selection.addRange(range);
        }
      }
    } catch (error) { /* ignore */ }
  }
  if (typeof opts.insertText === "string" && composer) {
    try {
      composer.focus();
      if (composer.isContentEditable) {
        document.execCommand("insertText", false, opts.insertText);
      } else if (composer.tagName === "TEXTAREA") {
        const setter = Object.getOwnPropertyDescriptor(
          HTMLTextAreaElement.prototype, "value"
        )?.set;
        if (setter) setter.call(composer, opts.insertText);
        composer.dispatchEvent(new Event("input", { bubbles: true }));
      }
    } catch (error) { /* ignore */ }
  }

  const nonSendPattern = /stop|voice|speech|dictat|mic|attach|upload|file|plus|model|menu|tool|feedback|停止|语音|听写|上传|附加|添加文件|选择模型/i;
  const sendLabelPattern = /^(?:send(?: (?:message|prompt))?|envoyer(?: le (?:message|prompt))?|senden|enviar|invia|发送(?:消息|提示)?|傳送(?:訊息|提示)?|送信|전송)(?:\s*\(enter\))?$/i;
  const sendSelector = 'button[data-testid="send-button"], #composer-submit-button';
  const form = composer ? composer.closest("form") : null;
  const sendRoot = form
    || (composer && (composer.closest('[data-type="unified-composer"], [data-chatgpt-composer]')
      || composer.parentElement?.parentElement || composer.parentElement));
  let send = null;
  let sendPresent = false;
  let sendCount = 0;
  if (sendRoot) {
    const buttons = Array.from(
      sendRoot.querySelectorAll('button, [role="button"]')
    ).filter(visible);
    const usable = (button) => !button.disabled
      && button.getAttribute("aria-disabled") !== "true";
    const primary = sendRoot.querySelector(sendSelector);
    if (primary && visible(primary)) {
      const testId = primary.getAttribute("data-testid") || "";
      const label = (
        primary.getAttribute("aria-label") || primary.getAttribute("title") || ""
      ).trim();
      if (!nonSendPattern.test(testId) && !nonSendPattern.test(label)) {
        sendPresent = true;
        if (usable(primary)) send = primary;
      }
    }
    const labeled = buttons.filter((button) => {
      const testId = button.getAttribute("data-testid") || "";
      const label = (
        button.getAttribute("aria-label") || button.getAttribute("title")
        || textOf(button)
      ).trim();
      return !nonSendPattern.test(testId) && !nonSendPattern.test(label)
        && sendLabelPattern.test(label);
    });
    if (labeled.length) {
      sendPresent = true;
      if (!send && labeled.length === 1 && usable(labeled[0])) {
        send = labeled[0];
      }
    }
    if (form) {
      const submits = Array.from(form.querySelectorAll('button[type="submit"]'))
        .filter((button) => {
          if (!visible(button)) return false;
          const testId = button.getAttribute("data-testid") || "";
          const label = (
            button.getAttribute("aria-label") || button.getAttribute("title") || ""
          ).trim();
          return !nonSendPattern.test(testId) && !nonSendPattern.test(label);
        });
      if (submits.length) {
        sendPresent = true;
        if (!send && submits.length === 1 && usable(submits[0])) {
          send = submits[0];
        }
      }
    }
    sendCount = sendPresent ? 1 : 0;
  }
  const sendRect = send ? send.getBoundingClientRect() : null;
  const sendPoint = sendRect
    ? {
        x: sendRect.left + sendRect.width / 2,
        y: sendRect.top + sendRect.height / 2,
      }
    : null;
  let sendReady = false;
  if (send && sendPoint) {
    const hit = document.elementFromPoint(sendPoint.x, sendPoint.y);
    sendReady = !!hit && (send === hit || send.contains(hit));
  }

  const fileInputAttr = "data-autoanswer-file-input";
  if (opts.markFileInput) {
    document.querySelectorAll("[" + fileInputAttr + "]").forEach(
      (el) => el.removeAttribute(fileInputAttr)
    );
  }
  let fileInputFound = false;
  if (opts.markFileInput) {
    const fileInputs = Array.from(
      document.querySelectorAll('input[type="file"]')
    );
    const imageInputs = fileInputs.filter(
      (el) => /image/i.test(el.getAttribute("accept") || "")
    );
    let fileInput = null;
    if (sendRoot) {
      fileInput = imageInputs.find((el) => sendRoot.contains(el)) || null;
    }
    if (!fileInput && imageInputs.length === 1) fileInput = imageInputs[0];
    if (!fileInput && sendRoot && imageInputs.length === 0) {
      fileInput = Array.from(sendRoot.querySelectorAll('input[type="file"]'))
        .find((el) => {
          const accept = (el.getAttribute("accept") || "").toLowerCase();
          return !accept || accept === "*" || accept === "*/*"
            || accept.includes("image");
        }) || null;
    }
    if (!fileInput && imageInputs.length > 1) fileInput = imageInputs[0];
    if (fileInput) {
      fileInput.setAttribute(fileInputAttr, "1");
      fileInputFound = true;
    }
  }
  const markedFileInput = document.querySelector(
    "[" + fileInputAttr + '="1"]'
  );
  const imageInputFileCount = markedFileInput && markedFileInput.files
    ? markedFileInput.files.length : 0;

  let composerImageCount = 0;
  let attachmentChipCount = 0;
  if (sendRoot) {
    composerImageCount = Array.from(sendRoot.querySelectorAll("img")).filter(
      (img) => {
        if (!visible(img)) return false;
        const rect = img.getBoundingClientRect();
        return (img.naturalWidth || 0) > 40 || rect.width > 40;
      }
    ).length;
    const fileLike = /\.(?:png|jpe?g|webp|gif|bmp|heic)|image|图片|圖片|截图|截圖|screenshot/i;
    attachmentChipCount = Array.from(sendRoot.querySelectorAll(
      '[role="group"][aria-label], [data-testid*="attachment"][aria-label]'
    )).filter((el) => (
      visible(el) && fileLike.test(el.getAttribute("aria-label") || "")
    )).length;
  }
  const composerHasAttachment = composerImageCount > 0
    || attachmentChipCount > 0;
  const uploadName = String(opts.uploadName || "");
  const attachmentHaystack = sendRoot
    ? (sendRoot.innerText || sendRoot.textContent || "") + " "
      + Array.from(sendRoot.querySelectorAll("[aria-label], [title], [alt]"))
        .map((el) => (
          (el.getAttribute("aria-label") || "") + " "
          + (el.getAttribute("title") || "") + " "
          + (el.getAttribute("alt") || "")
        )).join(" ")
    : "";
  const uploadNameSeen = !!uploadName && attachmentHaystack.includes(uploadName);
  const autoAnswerDraft = /autoanswer_screenshot_[A-Za-z0-9_]+\.png/i.test(
    attachmentHaystack
  ) || /(?:你是答题助手|你是学习辅助答疑助手|你是产品案例分析与AI协作助手|你是严格的产品评审会评委|请回答我上传的截图中的题目|请只回答第)/.test(
    composer ? (composer.innerText || composer.textContent || "") : ""
  );

  const stopButton = document.querySelector('[data-testid="stop-button"]');
  const stopLabeled = Array.from(
    document.querySelectorAll('button, [role="button"]')
  ).some((el) => {
    if (!visible(el)) return false;
    const label = (
      (el.getAttribute("aria-label") || el.getAttribute("title") || "") + " "
      + textOf(el)
    ).trim();
    return /(?:^|\b)stop(?: generating)?(?:\b|$)|停止(?:生成|回答)?/i.test(label);
  });
  const generating = (!!stopButton && visible(stopButton)) || stopLabeled;

  const assistantContentNode = (root) => {
    let candidates = Array.from(root.querySelectorAll(
      '[data-markdown-copy="contents"], '
      + '[data-markdown-text-style="assistant-message"], .markdown'
    )).filter(visible);
    // 取最外层、最后一个渲染块作为最终回答；思考摘要通常排在它前面。
    candidates = candidates.filter((el, index) => !candidates.some((
      other, otherIndex
    ) => otherIndex !== index && other !== el && other.contains(el)));
    return candidates.length ? candidates[candidates.length - 1] : root;
  };

  const messages = [];
  const roleNodes = Array.from(
    document.querySelectorAll("[data-message-author-role]")
  );
  for (const node of roleNodes) {
    if (!visible(node)) continue;
    const role = (node.getAttribute("data-message-author-role") || "").toLowerCase();
    if (role !== "user" && role !== "assistant") continue;
    const contentNode = role === "assistant"
      ? assistantContentNode(node)
      : (node.querySelector(
          '[data-testid="collapsible-user-message-content"], [data-user-message-bubble]'
        ) || node);
    const text = textOf(contentNode);
    if (!text) continue;
    const container = node.closest("[data-message-id]");
    const unitContainer = node.closest("[data-chatgpt-search-unit-key]");
    messages.push({
      role,
      text,
      id: (container && container.getAttribute("data-message-id"))
        || (unitContainer && unitContainer.getAttribute(
          "data-chatgpt-search-unit-key"
        ))
        || node.getAttribute("data-message-id") || "",
    });
  }
  if (messages.length === 0) {
    // 新版 ChatGPT 会话页使用 data-chatgpt-search-unit-key 标记每个消息，
    // 格式为 "<turn-uuid>:<index>:<user|assistant>"。旧版才用
    // article[data-testid*="conversation-turn"]。这里优先取新版，避免同时
    // 命中父子节点造成消息重复。
    let turns = Array.from(document.querySelectorAll(
      "[data-chatgpt-search-unit-key]"
    )).filter(visible);
    if (!turns.length) {
      turns = Array.from(document.querySelectorAll(
        'article[data-testid*="conversation-turn"], '
        + 'section[data-testid*="conversation-turn"]'
      )).filter(visible);
    }
    for (const turn of turns) {
      const unitKey = turn.getAttribute(
        "data-chatgpt-search-unit-key"
      ) || "";
      const roleNode = turn.querySelector("[data-message-author-role]");
      let role = (
        (roleNode && roleNode.getAttribute("data-message-author-role"))
        || turn.getAttribute("data-turn") || ""
      ).toLowerCase();
      if (role !== "user" && role !== "assistant" && unitKey) {
        const keyRole = (unitKey.split(":").pop() || "").toLowerCase();
        if (keyRole === "user" || keyRole === "assistant") {
          role = keyRole;
        }
      }
      if (role !== "user" && role !== "assistant") {
        const testId = turn.getAttribute("data-testid") || "";
        if (/-user$/i.test(testId)) role = "user";
        else if (/-assistant$/i.test(testId)) role = "assistant";
      }
      if (role !== "user" && role !== "assistant") continue;
      const contentNode = role === "assistant"
        ? assistantContentNode(roleNode || turn)
        : (roleNode || turn);
      const text = textOf(contentNode);
      if (!text) continue;
      messages.push({
        role,
        text,
        id: unitKey
          || turn.getAttribute("data-message-id")
          || turn.getAttribute("data-testid") || "",
      });
    }
  }
  if (messages.length === 0) {
    const main = document.querySelector("main") || document.body;
    const mainText = main ? (main.innerText || main.textContent || "") : "";
    const labelPattern = /(?:你说|您说|You\s+said|ChatGPT\s*(?:说|說|said))\s*[：:]/gi;
    const labels = Array.from(mainText.matchAll(labelPattern));
    if (labels.length) {
      const endPattern = /(?:到目前为止，这段对话对你有帮助吗|ChatGPT\s*(?:可能|也可能会|可能会)?\s*会?\s*(?:出错|犯错)|最新一条回复|Was this conversation helpful so far\?|ChatGPT (?:can|may) make mistakes\.?)/i;
      for (let index = 0; index < labels.length; index += 1) {
        const match = labels[index];
        const label = match[0] || "";
        const role = /^(?:你说|您说|You\s+said)/i.test(label)
          ? "user" : "assistant";
        const start = match.index + label.length;
        const end = index + 1 < labels.length
          ? labels[index + 1].index : mainText.length;
        let text = mainText.slice(start, end);
        if (role === "assistant") {
          const endMatch = endPattern.exec(text);
          if (endMatch) text = text.slice(0, endMatch.index);
        }
        text = clean(text);
        if (text) messages.push({ role, text, id: "" });
      }
    }
  }
  const userCount = messages.filter((message) => message.role === "user").length;
  const assistantCount = messages.filter(
    (message) => message.role === "assistant"
  ).length;
  const wholeBody = (document.body && document.body.innerText) || "";
  const conversationLoading = wholeBody.includes("正在加载 ChatGPT 对话");
  const conversationUnavailable = /无法加载(?:此?\s*ChatGPT\s*)?(?:对话|历史记录)|找不到此对话|对话不存在|Conversation (?:not found|unavailable)|couldn.t load/i.test(
    wholeBody
  );

  return {
    url: location.href,
    title,
    challenge,
    loginRequired,
    conversationLoading,
    conversationUnavailable,
    composerFound: !!composer,
    composerText,
    sendReady,
    sendPoint,
    sendPresent,
    sendCount,
    fileInputFound,
    imageInputFileCount,
    uploadNameSeen,
    composerHasAttachment,
    composerImageCount,
    attachmentChipCount,
    autoAnswerDraft,
    generating,
    messages,
    userCount,
    assistantCount,
  };
})
"""


class ChatGPTWebClient:
    """外部 ChatGPT 网页客户端。

    参数:
        cdp_url: 已启动并开放调试端口的 Microsoft Edge，例如
            http://127.0.0.1:9222
        chat_url: ChatGPT 首页地址
        timeout: 等待单次回复的最长秒数
        new_chat_per_session: 是否在本次程序启动后首次使用 GPT 时新开一个对话；
            之后本次运行中的所有问题都复用这个对话
        target_conversation_url: 本次任务要复用的指定 ChatGPT 对话 URL；
            提供时优先打开该对话。若打不开，程序会新建对话并按当前时间命名，
            同一次运行的所有题目仍固定走这个新对话。
        cdp_timeout: 连接调试端口的短超时（秒）
        page_ready_timeout: 等待页面/输入框出现的秒数
    """

    def __init__(
        self,
        cdp_url: str = "http://127.0.0.1:9222",
        chat_url: str = CHATGPT_URL,
        timeout: float = 120.0,
        new_chat_per_session: bool = True,
        target_conversation_url: Optional[str] = None,
        cdp_timeout: float = 3.0,
        page_ready_timeout: float = 30.0,
        poll_interval: float = 0.5,
    ):
        self.cdp_url = (cdp_url or "http://127.0.0.1:9222").rstrip("/")
        self.chat_url = chat_url or CHATGPT_URL
        self.timeout = max(1.0, float(timeout))
        self.new_chat_per_session = bool(new_chat_per_session)
        self.target_conversation_url = self._normalize_target_url(
            target_conversation_url
        )
        self.cdp_timeout = max(0.5, float(cdp_timeout))
        self.page_ready_timeout = max(3.0, float(page_ready_timeout))
        self.poll_interval = max(0.2, float(poll_interval))

        # 本次程序运行固定使用的 ChatGPT 标签页和对话。
        self._target_id: Optional[str] = None
        self._conversation_url: Optional[str] = None
        self._session_chat_ready = False
        self._pending_fallback_title: Optional[str] = None
        self._fallback_conversation_title: Optional[str] = None
        # 一旦某次发送可能已经提交但没等到确认，本次进程内不再自动发新消息，
        # 防止 ChatGPT 已收到问题却因页面状态识别失败而被重复上传。
        self._send_state_uncertain = False
        self._conversation_has_messages = False
        self._force_new_chat = False

    # ------------------------------------------------------------------
    # CDP 连接与页面选择
    # ------------------------------------------------------------------
    def _http_json(self, path: str, method: str = "GET") -> Any:
        try:
            return http_json(
                self.cdp_url, path, timeout=self.cdp_timeout, method=method
            )
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            raise ChatGPTWebError(
                f"无法连接 ChatGPT 调试浏览器（{self.cdp_url}）。"
                "请先运行 start_chatgpt_browser.bat，并保持该浏览器打开。"
            ) from exc
        except (ValueError, OSError, CDPError) as exc:
            raise ChatGPTWebError(
                f"读取 ChatGPT 调试浏览器信息失败（{self.cdp_url}）：{exc}"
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

    @staticmethod
    def _target_url(target: Dict) -> str:
        return str(target.get("url") or "")

    def _find_target(self) -> Dict:
        targets = self._page_targets(self._http_json("/json/list"))
        if self._target_id:
            for target in targets:
                if str(target.get("id") or "") == self._target_id:
                    return target
            self._target_id = None
        chat_pages = [
            target for target in targets
            if _host_is_chatgpt(self._target_url(target))
        ]
        if chat_pages:
            return chat_pages[0]
        auth_pages = [
            target for target in targets
            if _host_is_auth(self._target_url(target))
        ]
        if auth_pages:
            return auth_pages[0]

        encoded_url = urllib.parse.quote(self.chat_url, safe=":/?&=%")
        try:
            opened = self._http_json(f"/json/new?{encoded_url}", method="PUT")
        except ChatGPTWebError:
            opened = None
        if isinstance(opened, dict) and opened.get("webSocketDebuggerUrl"):
            logger.info("已在调试浏览器中打开 ChatGPT 标签页")
            return opened

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            targets = self._page_targets(self._http_json("/json/list"))
            chat_pages = [
                target for target in targets
                if _host_is_chatgpt(self._target_url(target))
            ]
            if chat_pages:
                logger.info("已在调试浏览器中打开 ChatGPT 标签页")
                return chat_pages[0]
            time.sleep(0.25)
        raise ChatGPTWebError(
            "调试浏览器中没有 ChatGPT 网页，且自动打开标签页失败。"
            "请手动打开 https://chatgpt.com/ 后重试。"
        )

    def _open_connection(self) -> CDPWebSocket:
        try:
            target = self._find_target()
        except ChatGPTWebError:
            raise
        except Exception as exc:  # pylint: disable=broad-except
            raise ChatGPTWebError(f"查找 ChatGPT 网页失败：{exc}") from exc
        self._target_id = str(target.get("id") or "") or None
        try:
            return CDPWebSocket(target["webSocketDebuggerUrl"], self.cdp_timeout)
        except Exception as exc:  # pylint: disable=broad-except
            raise ChatGPTWebError(
                f"连接 ChatGPT 网页失败：{exc}。请确认调试浏览器仍在运行，"
                "并且没有被安全软件拦截。"
            ) from exc

    def _eval(self, conn: CDPWebSocket, expression: str,
              timeout: Optional[float] = None,
              await_promise: bool = False) -> Any:
        result = conn.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": bool(await_promise),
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
            raise ChatGPTWebError(f"ChatGPT 页面脚本异常：{description}")
        return result.get("result", {}).get("value")

    def _state(self, conn: CDPWebSocket, focus: bool = False,
               insert_text: Optional[str] = None,
               mark_file_input: bool = False,
               upload_name: Optional[str] = None) -> Dict:
        options: Dict[str, Any] = {"focus": focus}
        if insert_text is not None:
            options["insertText"] = insert_text
        if mark_file_input:
            options["markFileInput"] = True
        if upload_name:
            options["uploadName"] = upload_name
        expression = f"({_CHATGPT_STATE_JS})({json.dumps(options, ensure_ascii=False)})"
        value = self._eval(conn, expression)
        if not isinstance(value, dict):
            return {}
        return value

    def _check_page_failures(self, state: Dict) -> None:
        if state.get("challenge"):
            raise ChatGPTWebVerificationRequired(
                "ChatGPT 网页要求人工完成验证（Cloudflare/验证码）。"
                "请先在调试浏览器中手动完成验证；程序不会绕过验证。"
            )
        if state.get("loginRequired"):
            raise ChatGPTWebLoginRequired(
                "ChatGPT 网页尚未登录。请先运行 start_chatgpt_browser.bat，"
                "在打开的浏览器中登录 ChatGPT，再开始识别。"
            )

    def _navigate(self, conn: CDPWebSocket, url: str) -> None:
        try:
            result = conn.call(
                "Page.navigate", {"url": url},
                timeout=max(5.0, self.cdp_timeout),
            )
        except CDPError as exc:
            raise ChatGPTWebError(f"打开 ChatGPT 页面失败：{exc}") from exc
        if result.get("errorText"):
            raise ChatGPTWebError(
                f"打开 ChatGPT 页面失败：{result['errorText']}"
            )

    def _ensure_chat_page(self, conn: CDPWebSocket) -> Dict:
        deadline = time.monotonic() + min(10.0, self.page_ready_timeout)
        while time.monotonic() < deadline:
            try:
                state = self._state(conn)
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                time.sleep(self.poll_interval)
                continue
            if not state:
                time.sleep(self.poll_interval)
                continue
            self._check_page_failures(state)
            url = str(state.get("url") or "")
            if _host_is_chatgpt(url):
                return state
            if _host_is_auth(url):
                raise ChatGPTWebLoginRequired(
                    "ChatGPT 网页尚未登录。请先运行 start_chatgpt_browser.bat，"
                    "在打开的浏览器中登录 ChatGPT，再开始识别。"
                )
            if url:
                self._navigate(conn, self.chat_url)
                return {}
            time.sleep(self.poll_interval)
        self._navigate(conn, self.chat_url)
        return {}

    def _probe_session(self, conn: CDPWebSocket) -> Optional[bool]:
        """页面加载不到输入框时，用 ChatGPT 自己的会话端点判断是否已登录。"""
        expression = r"""
(async () => {
  try {
    const response = await fetch('/api/auth/session', { credentials: 'include' });
    if (response.status === 401) return { status: 401, loggedIn: false };
    if (!response.ok) return { status: response.status, unknown: true };
    const data = await response.json();
    return {
      status: response.status,
      loggedIn: !!(data && data.user && data.user.id),
    };
  } catch (error) {
    return { error: String(error && error.message || error) };
  }
})()
"""
        try:
            result = self._eval(
                conn, expression, timeout=8.0, await_promise=True
            )
        except Exception:  # pylint: disable=broad-except
            return None
        if not isinstance(result, dict):
            return None
        if result.get("loggedIn") is False or result.get("status") == 401:
            return False
        if result.get("loggedIn") is True:
            return True
        return None

    def _wait_for_ready(self, conn: CDPWebSocket) -> Dict:
        deadline = time.monotonic() + self.page_ready_timeout
        last_state: Dict = {}
        while time.monotonic() < deadline:
            try:
                state = self._state(conn)
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                time.sleep(self.poll_interval)
                continue
            if not state:
                time.sleep(self.poll_interval)
                continue
            last_state = state
            self._check_page_failures(state)
            if state.get("conversationUnavailable"):
                raise ChatGPTConversationUnavailable(
                    "ChatGPT 页面提示当前对话无法加载（历史过长或页面异常）。"
                )
            if (
                state.get("composerFound")
                and not state.get("conversationLoading")
            ):
                return state
            time.sleep(self.poll_interval)

        if _host_is_chatgpt(str(last_state.get("url") or "")):
            login_ok = self._probe_session(conn)
            if login_ok is False:
                raise ChatGPTWebLoginRequired(
                    "ChatGPT 网页尚未登录。请先运行 start_chatgpt_browser.bat，"
                    "在打开的浏览器中登录 ChatGPT，再开始识别。"
                )
        raise ChatGPTWebError(
            "找不到 ChatGPT 聊天输入框：可能未登录、页面仍在加载、"
            "Cloudflare 验证尚未完成或页面已改版。"
        )

    # ------------------------------------------------------------------
    # 新对话与发送
    # ------------------------------------------------------------------
    @staticmethod
    def _route_path(url: str) -> str:
        try:
            return urllib.parse.urlparse(url).path or "/"
        except ValueError:
            return ""

    @staticmethod
    def _normalize_target_url(value: Optional[str]) -> Optional[str]:
        raw = str(value or "").strip()
        if not raw:
            return None
        if raw.startswith("/"):
            raw = urllib.parse.urljoin(CHATGPT_URL, raw)
        return raw

    @classmethod
    def _timestamp_title(cls) -> str:
        return time.strftime("%Y-%m-%d %H:%M:%S")

    @classmethod
    def _is_blank_new_chat(cls, state: Dict) -> bool:
        path = cls._route_path(str(state.get("url") or ""))
        return (
            bool(state.get("composerFound"))
            and not state.get("messages")
            and path in ("/", "/new")
        )

    def _prepare_target_conversation(
        self, conn: CDPWebSocket, current: Dict
    ) -> Dict:
        """打开并固定使用配置指定的 ChatGPT 对话。"""
        target = self.target_conversation_url
        if not target:
            raise ChatGPTConversationUnavailable("未配置指定的 ChatGPT 对话 URL")
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme not in ("http", "https") or not _host_is_chatgpt(target):
            raise ChatGPTConversationUnavailable(
                f"指定的 ChatGPT 对话 URL 无效：{target}"
            )
        target_path = self._conversation_path(target)
        if not target_path:
            raise ChatGPTConversationUnavailable(
                f"指定的 ChatGPT 对话 URL 缺少对话路径：{target}"
            )

        self._check_page_failures(current)
        if current.get("generating"):
            raise ChatGPTWebError(
                "ChatGPT 上一条回复还在生成，暂时不能发送新问题。"
            )

        current_url = str(current.get("url") or "")
        current_path = self._conversation_path(current_url)
        if current_path != target_path:
            logger.info("打开指定的 ChatGPT 对话：%s", target)
            try:
                self._navigate(conn, target)
            except ChatGPTWebError as exc:
                raise ChatGPTConversationUnavailable(
                    f"打开指定 ChatGPT 对话失败：{exc}"
                ) from exc

        try:
            state = self._wait_for_ready(conn)
        except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
            raise
        except ChatGPTWebError as exc:
            raise ChatGPTConversationUnavailable(
                f"指定 ChatGPT 对话无法打开或加载超时：{exc}"
            ) from exc

        self._check_page_failures(state)
        if state.get("conversationUnavailable"):
            raise ChatGPTConversationUnavailable(
                "ChatGPT 页面提示目标对话无法加载。"
            )
        if state.get("generating"):
            raise ChatGPTWebError(
                "ChatGPT 上一条回复还在生成，暂时不能发送新问题。"
            )
        if self._conversation_path(str(state.get("url") or "")) != target_path:
            raise ChatGPTConversationUnavailable(
                "打开指定 ChatGPT 对话后页面没有停留在目标对话上。"
            )

        self._conversation_url = target
        logger.info("已选定本次运行固定使用的 ChatGPT 对话：%s", target)
        return state

    def _prepare_new_chat(self, conn: CDPWebSocket, current: Dict) -> Dict:
        self._check_page_failures(current)
        if current.get("generating"):
            raise ChatGPTWebError(
                "ChatGPT 上一条回复还在生成，暂时不能发送新问题。"
                "已跳过本次网页调用，将由备选处理。"
            )
        has_draft = (
            bool(str(current.get("composerText") or "").strip())
            or bool(current.get("composerHasAttachment"))
        )
        if has_draft and not current.get("autoAnswerDraft"):
            raise ChatGPTWebError(
                "ChatGPT 输入框里已有未发送的草稿或附件；为避免丢失内容，"
                "本次不会自动打开新对话。请先发送或清空草稿。"
            )
        if has_draft:
            current = self._clear_auto_draft(conn, current)
            if self._has_unsent_content(current):
                raise ChatGPTWebError(
                    "自动草稿清理后输入框仍有内容，本次不打开新对话。"
                )

        self._navigate(conn, CHATGPT_NEW_CHAT_URL)
        deadline = time.monotonic() + self.page_ready_timeout
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            try:
                state = self._state(conn)
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not state:
                continue
            self._check_page_failures(state)
            if self._is_blank_new_chat(state):
                if self._has_unsent_content(state):
                    if not state.get("autoAnswerDraft"):
                        raise ChatGPTWebError(
                            "ChatGPT 新对话输入框里已有你未发送的草稿或附件；"
                            "为避免丢失内容，本次不会覆盖。请手动发送或清空。"
                        )
                    state = self._clear_auto_draft(conn, state)
                    if self._has_unsent_content(state):
                        raise ChatGPTWebError(
                            "ChatGPT 新对话里仍有未清空的自动草稿，本次不发送。"
                        )
                return state
        raise ChatGPTWebError(
            "打开 ChatGPT 新对话后没有出现空白聊天输入框。"
        )

    @staticmethod
    def _is_recoverable_page_error(exc: BaseException) -> bool:
        """页面没加载好/截图上传入口异常时，可重启 Edge 后换新对话重试。"""
        if isinstance(
            exc,
            (
                ChatGPTWebLoginRequired,
                ChatGPTWebVerificationRequired,
                ChatGPTWebSubmissionUnconfirmed,
            ),
        ):
            return False
        if isinstance(exc, (
            ChatGPTConversationUnavailable,
            TimeoutError,
            socket.timeout,
            CDPError,
        )):
            return True
        if not isinstance(exc, ChatGPTWebError):
            return False
        text = str(exc)
        markers = (
            "找不到 ChatGPT 聊天输入框",
            "截图上传到 ChatGPT 未确认",
            "无法确认 ChatGPT 输入框内容",
            "向 ChatGPT 输入框写入问题失败",
            "无法连接 ChatGPT 调试浏览器",
            "读取 ChatGPT 调试浏览器信息失败",
            "ChatGPT 页面脚本异常",
            "ChatGPT 对话历史尚未加载完成",
        )
        return any(marker in text for marker in markers)

    def _restart_browser_for_recovery(self) -> bool:
        """失败恢复：重启专用调试 Edge，并准备一个全新的时间对话。"""
        try:
            from chatgpt_browser import restart_chatgpt_browser
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("无法导入浏览器重启工具: %s", exc)
            return False
        try:
            restarted = restart_chatgpt_browser(
                self.cdp_url, self.chat_url
            )
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("重启专用 Edge 异常: %s", exc)
            return False
        if not restarted:
            return False
        self._target_id = None
        self._conversation_url = None
        self._session_chat_ready = False
        self._conversation_has_messages = False
        self._pending_fallback_title = None
        self._force_new_chat = True
        logger.warning(
            "ChatGPT 页面/截图上传异常，已重启专用 Edge；"
            "下一次尝试会新建一个时间命名的对话继续本题"
        )
        return True

    def _start_new_chat_session(
        self, conn: CDPWebSocket, current: Optional[Dict] = None
    ) -> Dict:
        """新建一个时间命名的对话，并把它固定为本次运行的新对话。"""
        state = self._prepare_new_chat(conn, current or {})
        self._session_chat_ready = True
        self._conversation_url = None
        self._conversation_has_messages = False
        self._force_new_chat = False
        self._pending_fallback_title = self._timestamp_title()
        logger.info(
            "已新建 ChatGPT 对话；后续问题将复用它，首轮完成后按时间命名为 %s",
            self._pending_fallback_title,
        )
        return state

    def _rename_conversation(
        self, conn: CDPWebSocket, title: str
    ) -> bool:
        """用 ChatGPT 网页内部接口把当前对话重命名为指定标题。"""
        url = str(self._conversation_url or "")
        path = self._conversation_path(url)
        if not path:
            return False
        conversation_id = path.rstrip("/").rsplit("/", 1)[-1]
        if not conversation_id:
            return False
        id_json = json.dumps(conversation_id)
        title_json = json.dumps(title, ensure_ascii=False)
        expression = (
            "(async () => {\n"
            "  const cid = " + id_json + ";\n"
            "  const title = " + title_json + ";\n"
            "  try {\n"
            "    const sr = await fetch('/api/auth/session', "
            "{credentials:'include', cache:'no-store'});\n"
            "    if (!sr.ok) return {ok:false, stage:'session', status:sr.status};\n"
            "    const session = await sr.json();\n"
            "    if (!session || !session.accessToken) "
            "return {ok:false, stage:'session', error:'no_token'};\n"
            "    const headers = {\n"
            "      'Content-Type': 'application/json',\n"
            "      'Authorization': 'Bearer ' + session.accessToken\n"
            "    };\n"
            "    if (session.account && session.account.id) "
            "headers['ChatGPT-Account-Id'] = session.account.id;\n"
            "    const r = await fetch('/backend-api/conversation/' + "
            "encodeURIComponent(cid), {\n"
            "      method: 'PATCH', credentials: 'include', headers,\n"
            "      body: JSON.stringify({title})\n"
            "    });\n"
            "    const text = await r.text();\n"
            "    return {ok: r.ok, status: r.status, detail: text.slice(0, 200)};\n"
            "  } catch (e) {\n"
            "    return {ok:false, stage:'exception', error:String(e)};\n"
            "  }\n"
            "})()"
        )
        try:
            result = self._eval(
                conn, expression, timeout=20.0, await_promise=True
            )
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("重命名 ChatGPT 对话失败：%s", exc)
            return False
        if not isinstance(result, dict) or not result.get("ok"):
            logger.warning(
                "重命名 ChatGPT 对话失败（%s）：%s",
                title, result,
            )
            return False
        logger.info("已将 ChatGPT 对话重命名为：%s", title)
        return True

    def _maybe_rename_fallback(self, conn: CDPWebSocket) -> None:
        title = self._pending_fallback_title
        if not title or not self._conversation_url:
            return
        if self._is_local_conversation_url(self._conversation_url):
            if not self._wait_for_real_conversation_url(conn, timeout=15.0):
                logger.warning(
                    "暂时拿不到真实 ChatGPT 对话地址，时间命名将在后续题目时重试"
                )
                return
        if self._rename_conversation(conn, title):
            self._fallback_conversation_title = title
            self._pending_fallback_title = None
            # ChatGPT 的内部接口已经改了服务端标题，但当前页面侧边栏仍缓存
            # 自动生成的旧标题；刷新当前对话，让用户看到时间命名。
            try:
                self._navigate(conn, self._conversation_url)
                state = self._wait_for_ready(conn)
                self._check_page_failures(state)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning(
                    "标题已写入但刷新 ChatGPT 页面失败：%s", exc
                )
        else:
            logger.warning(
                "本次时间命名未成功，将在后续题目时重试：%s", title
            )

    @staticmethod
    def _has_unsent_content(state: Dict) -> bool:
        return bool(
            str(state.get("composerText") or "").strip()
            or state.get("composerHasAttachment")
        )

    @staticmethod
    def _conversation_path(url: str) -> str:
        path = ChatGPTWebClient._route_path(url or "")
        return "" if path in ("", "/", "/new") else path

    @classmethod
    def _is_real_conversation_url(cls, url: str) -> bool:
        """ChatGPT 已同步到服务端的真实对话 URL（不是 local-chatgpt 临时地址）。"""
        if not _host_is_chatgpt(url):
            return False
        path = cls._conversation_path(url)
        if not path:
            return False
        if "local-chatgpt" in path.lower():
            return False
        return "/c/" in path

    @classmethod
    def _is_local_conversation_url(cls, url: str) -> bool:
        return "local-chatgpt" in cls._conversation_path(url).lower()

    @staticmethod
    def _has_new_user_message(baseline: Dict, state: Dict) -> bool:
        baseline_messages = baseline.get("messages") or []
        current_messages = state.get("messages") or []
        baseline_ids = _message_role_ids(baseline_messages, "user")
        current_ids = _message_role_ids(current_messages, "user")
        if current_ids - baseline_ids:
            return True
        if baseline_ids or current_ids:
            # 有稳定消息 ID 时不能再用 DOM 数量兜底：会话虚拟化后数量会
            # 停在一个较小的上限，旧消息轮换也会让“最后一条”变化。
            return False
        return int(state.get("userCount") or 0) > int(
            baseline.get("userCount") or 0
        )

    @staticmethod
    def _find_new_assistant_message(
        baseline: Dict, state: Dict
    ) -> Optional[Dict]:
        baseline_messages = baseline.get("messages") or []
        current_messages = state.get("messages") or []
        baseline_ids = _message_role_ids(
            baseline_messages, "assistant"
        )
        current_ids = _message_role_ids(current_messages, "assistant")
        new_assistants = [
            message for message in current_messages
            if (
                isinstance(message, dict)
                and str(message.get("role") or "").lower() == "assistant"
                and str(message.get("id") or "")
                and str(message.get("id") or "") not in baseline_ids
            )
        ]
        if new_assistants:
            return new_assistants[-1]
        if baseline_ids or current_ids:
            return None
        current_last = _last_message_for_role(
            current_messages, "assistant"
        )
        if not current_last:
            return None
        if int(state.get("assistantCount") or 0) > int(
            baseline.get("assistantCount") or 0
        ):
            return current_last
        return None

    def _remember_current_conversation(self, state: Dict) -> None:
        if self._conversation_url:
            return
        url = str(state.get("url") or "")
        if _host_is_chatgpt(url) and self._conversation_path(url):
            self._conversation_url = url

    def _wait_for_history_loaded(
        self, conn: CDPWebSocket, state: Dict, timeout: float = 15.0
    ) -> Dict:
        """复用已有对话时，等页面把历史消息真正挂载出来。

        对话首轮改名后程序会刷新页面；新页面先出现输入框，历史消息稍后才
        渲染。若此时立刻取空消息列表当基线，旧消息随后出现会被误判成
        “本轮新回复”，导致问题没发出去就返回旧答案。
        """
        if state.get("messages"):
            return state
        deadline = time.monotonic() + max(1.0, float(timeout))
        last_state = state
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            try:
                last_state = self._state(conn)
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not last_state:
                continue
            self._check_page_failures(last_state)
            if last_state.get("messages"):
                return last_state
        raise ChatGPTWebError(
            "ChatGPT 对话历史尚未加载完成，为避免把旧答案当成本轮回复，"
            "本次不发送。请等待页面加载完成或重启程序。"
        )

    def _wait_for_real_conversation_url(
        self, conn: CDPWebSocket, timeout: float = 12.0
    ) -> bool:
        """等 ChatGPT 把 local-chatgpt 临时地址切换成真实 /c/<id> 地址。

        新对话首轮回复期间，页面 URL 可能是 local-chatgpt:<uuid>；
        直接用这个值做内部接口重命名会返回 400，而且下一题会误以为
        页面已经切到别的对话。这里等到真实地址出现后再固定它。
        """
        if self._is_real_conversation_url(str(self._conversation_url or "")):
            return True
        deadline = time.monotonic() + max(1.0, float(timeout))
        while time.monotonic() < deadline:
            try:
                state = self._state(conn)
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                state = None
            if state:
                self._check_page_failures(state)
                url = str(state.get("url") or "")
                if self._is_real_conversation_url(url):
                    self._conversation_url = url
                    logger.info("ChatGPT 对话地址已同步为：%s", url)
                    return True
            time.sleep(self.poll_interval)
        logger.warning(
            "ChatGPT 仍停留在临时对话地址，尚未同步到服务端真实对话；"
            "稍后会继续等待/重试。"
        )
        return False

    def _wait_for_conversation(
        self, conn: CDPWebSocket, target_url: str
    ) -> Dict:
        """等待页面真正加载到指定对话，避免在旧对话上发送。"""
        saved_path = self._conversation_path(target_url)
        deadline = time.monotonic() + min(self.page_ready_timeout, 12.0)
        while True:
            state = self._wait_for_ready(conn)
            current_url = str(state.get("url") or "")
            if (
                _host_is_chatgpt(current_url)
                and self._conversation_path(current_url) == saved_path
            ):
                return state
            if time.monotonic() >= deadline:
                raise ChatGPTWebError(
                    "未能返回本次启动固定使用的 ChatGPT 对话。"
                )
            time.sleep(self.poll_interval)

    def _prepare_session_reuse(
        self, conn: CDPWebSocket, current: Dict
    ) -> Dict:
        """继续本次启动固定使用的 ChatGPT 对话，不新建对话。"""
        self._check_page_failures(current)
        state = current

        if state.get("generating"):
            raise ChatGPTWebError(
                "ChatGPT 上一条回复还在生成，暂时不能发送新问题。"
                "已跳过本次网页调用，将由备选处理。"
            )

        current_url = str(state.get("url") or "")
        if (
            self._is_local_conversation_url(
                str(self._conversation_url or "")
            )
            and self._is_real_conversation_url(current_url)
        ):
            # 新对话从 local-chatgpt 临时地址同步到真实地址；这是同一对话，
            # 不能把真实地址误判成“切到别的对话”再跳回临时地址。
            self._conversation_url = current_url
        if self._conversation_url and _host_is_chatgpt(current_url):
            saved_path = self._conversation_path(self._conversation_url)
            current_path = self._conversation_path(current_url)
            if saved_path and current_path != saved_path:
                logger.info("ChatGPT 标签页已切换到其他对话，返回本次固定对话")
                self._navigate(conn, self._conversation_url)
                state = self._wait_for_conversation(
                    conn, self._conversation_url
                )
                self._check_page_failures(state)

        if state.get("generating"):
            raise ChatGPTWebError(
                "ChatGPT 上一条回复还在生成，暂时不能发送新问题。"
                "已跳过本次网页调用，将由备选处理。"
            )
        self._remember_current_conversation(state)

        if self._has_unsent_content(state):
            if not state.get("autoAnswerDraft"):
                raise ChatGPTWebError(
                    "ChatGPT 输入框里已有未发送的草稿或附件；为避免丢失内容，"
                    "本次不会自动发送。请先发送或清空草稿。"
                )
            state = self._clear_auto_draft(conn, state)
            if self._has_unsent_content(state):
                raise ChatGPTWebError(
                    "AutoAnswer 自动草稿清理后输入框仍有内容，本次不发送。"
                    "请手动清空 ChatGPT 输入框后重试。"
                )

        self._ensure_can_send(state)
        return state

    def _ensure_can_send(self, state: Dict) -> None:
        if state.get("challenge"):
            self._check_page_failures(state)
        if state.get("loginRequired"):
            self._check_page_failures(state)
        if not state.get("composerFound"):
            raise ChatGPTWebError("找不到 ChatGPT 聊天输入框。")
        if state.get("generating"):
            raise ChatGPTWebError(
                "ChatGPT 上一条回复还在生成，暂时不能发送新问题。"
            )
        if (
            str(state.get("composerText") or "").strip()
            or state.get("composerHasAttachment")
        ):
            raise ChatGPTWebError(
                "ChatGPT 输入框里已有未发送的草稿或附件，为避免覆盖你的内容，"
                "本次不自动发送。请先发送或清空草稿；本次将由备选处理。"
            )

    def _clear_auto_draft(
        self, conn: CDPWebSocket, state: Dict
    ) -> Dict:
        """清掉 AutoAnswer 上次失败遗留的自动草稿和自动截图附件。

        ChatGPT 会把输入框草稿保存在本地，单纯打开 /new 或刷新页面不会清掉，
        因而需要在输入框里真正执行全选删除并移除自动上传的截图。
        用户自己写的草稿绝不自动删除。
        """
        self._check_page_failures(state)
        if not state.get("autoAnswerDraft"):
            raise ChatGPTWebError(
                "ChatGPT 输入框里已有非 AutoAnswer 自动生成的草稿或附件；"
                "为避免丢失你的内容，本次不会自动清理。请手动发送或清空。"
            )

        def remove_auto_images() -> int:
            expression = """(() => {
              const comp = document.querySelector(
                '#prompt-textarea, [data-testid="prompt-textarea"], '
                + 'div[contenteditable="true"]'
              );
              const root = comp
                ? (comp.closest('form') || comp.closest('main') || document)
                : document;
              const buttons = Array.from(
                root.querySelectorAll('button, [role="button"]')
              ).filter((b) => {
                const label = (b.getAttribute('aria-label') || '') + ' '
                  + (b.getAttribute('title') || '');
                const visible = !!(
                  b.offsetWidth || b.offsetHeight || b.getClientRects().length
                );
                return visible
                  && /(?:移除|remove)/i.test(label)
                  && /autoanswer_screenshot_/i.test(label);
              });
              buttons.forEach((b) => b.click());
              return buttons.length;
            })()"""
            value = self._eval(conn, expression)
            return int(value) if isinstance(value, (int, float)) else 0

        def select_composer_content() -> bool:
            expression = """(() => {
              const comp = document.querySelector(
                '#prompt-textarea, [data-testid="prompt-textarea"], '
                + 'div[contenteditable="true"]'
              );
              if (!comp) return false;
              comp.focus();
              const range = document.createRange();
              range.selectNodeContents(comp);
              const selection = window.getSelection();
              if (!selection) return false;
              selection.removeAllRanges();
              selection.addRange(range);
              return true;
            })()"""
            return bool(self._eval(conn, expression))

        def press_backspace() -> None:
            base = {
                "key": "Backspace",
                "code": "Backspace",
                "windowsVirtualKeyCode": 8,
                "nativeVirtualKeyCode": 8,
            }
            conn.call(
                "Input.dispatchKeyEvent",
                {**base, "type": "rawKeyDown"},
                timeout=max(5.0, self.cdp_timeout),
            )
            conn.call(
                "Input.dispatchKeyEvent",
                {**base, "type": "keyUp"},
                timeout=max(5.0, self.cdp_timeout),
            )

        logger.info("检测到上次自动生成但未发送的草稿，正在清空输入框")
        deadline = time.monotonic() + 6.0
        last_state = state
        while time.monotonic() < deadline:
            remove_auto_images()
            if self._has_unsent_content(last_state):
                self._state(conn, focus=True)
                if select_composer_content():
                    press_backspace()
            time.sleep(self.poll_interval)
            last_state = self._state(conn)
            self._check_page_failures(last_state)
            if not self._has_unsent_content(last_state):
                logger.info("自动草稿已清空，继续本次 ChatGPT 调用")
                return last_state
        raise ChatGPTWebError(
            "无法清空上一次遗留的 AutoAnswer 自动草稿/截图附件；"
            "为避免重复上传或覆盖内容，本次不发送。"
            "请手动清空 ChatGPT 输入框后重试。"
        )

    def _click_point(self, conn: CDPWebSocket, point: Dict) -> None:
        try:
            x = float(point["x"])
            y = float(point["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ChatGPTWebError("ChatGPT 发送按钮坐标无效") from exc
        try:
            conn.call("Input.dispatchMouseEvent", {
                "type": "mouseMoved", "x": x, "y": y,
            }, timeout=max(5.0, self.cdp_timeout))
            conn.call("Input.dispatchMouseEvent", {
                "type": "mousePressed",
                "x": x,
                "y": y,
                "button": "left",
                "buttons": 1,
                "clickCount": 1,
            }, timeout=max(5.0, self.cdp_timeout))
            conn.call("Input.dispatchMouseEvent", {
                "type": "mouseReleased",
                "x": x,
                "y": y,
                "button": "left",
                "buttons": 0,
                "clickCount": 1,
            }, timeout=max(5.0, self.cdp_timeout))
        except CDPError as exc:
            raise ChatGPTWebError(f"点击 ChatGPT 发送按钮失败：{exc}") from exc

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
            raise ChatGPTWebError(f"按下 ChatGPT 发送键失败：{exc}") from exc

    def _upload_image(self, conn: CDPWebSocket, image_path: str,
                      baseline_state: Dict) -> Dict:
        path = os.path.abspath(image_path)
        if not os.path.isfile(path):
            raise ChatGPTWebError(f"截图文件不存在，无法上传：{image_path}")

        state = None
        input_deadline = time.monotonic() + 10.0
        while time.monotonic() < input_deadline:
            try:
                state = self._state(conn, mark_file_input=True)
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                state = None
            if state:
                self._check_page_failures(state)
                if state.get("fileInputFound"):
                    break
            time.sleep(self.poll_interval)
        if not state or not state.get("fileInputFound"):
            raise ChatGPTWebError(
                "找不到 ChatGPT 图片上传输入框（input[type=file][accept*=image]）。"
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
            raise ChatGPTWebError(f"定位 ChatGPT 图片上传输入框失败：{exc}") from exc
        object_id = result.get("result", {}).get("objectId")
        if not object_id:
            raise ChatGPTWebError("ChatGPT 图片上传输入框已失效。")

        try:
            conn.call(
                "DOM.setFileInputFiles",
                {"files": [path], "objectId": object_id},
                timeout=max(10.0, self.cdp_timeout),
            )
        except (CDPError, TimeoutError, socket.timeout) as exc:
            raise ChatGPTWebError(f"向 ChatGPT 选择截图文件失败：{exc}") from exc

        basename = os.path.basename(path)
        baseline_images = int(baseline_state.get("composerImageCount") or 0)
        baseline_chips = int(baseline_state.get("attachmentChipCount") or 0)
        upload_deadline = time.monotonic() + 20.0
        while time.monotonic() < upload_deadline:
            time.sleep(self.poll_interval)
            try:
                state = self._state(conn, upload_name=basename)
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not state:
                continue
            self._check_page_failures(state)
            if state.get("generating"):
                raise ChatGPTWebError(
                    "ChatGPT 在截图上传期间意外开始生成回复。"
                )
            if (
                state.get("uploadNameSeen")
                or int(state.get("composerImageCount") or 0) > baseline_images
                or int(state.get("attachmentChipCount") or 0) > baseline_chips
            ):
                logger.info("ChatGPT 截图上传已确认（%s）", basename)
                return state
        raise ChatGPTWebError(
            "截图上传到 ChatGPT 未确认（可能上传失败、账号不支持图片或页面改版）。"
            "本次将回退 DeepSeek；请检查调试浏览器里的附件状态。"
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

        # 聚焦输入框；CDP 的 Input.insertText 会触发 ProseMirror/React 的正常输入事件。
        self._state(conn, focus=True)
        try:
            conn.call(
                "Input.insertText", {"text": prompt},
                timeout=max(10.0, self.cdp_timeout),
            )
        except (CDPError, TimeoutError, socket.timeout) as exc:
            raise ChatGPTWebError(f"向 ChatGPT 输入框写入问题失败：{exc}") from exc

        expected = _normalize_ws(prompt)
        deadline = time.monotonic() + 12.0
        ready_state: Optional[Dict] = None
        while time.monotonic() < deadline:
            state = self._state(conn)
            if state:
                self._check_page_failures(state)
                if state.get("generating"):
                    raise ChatGPTWebError("ChatGPT 在输入问题后意外开始生成回复。")
                actual = _normalize_ws(str(state.get("composerText") or ""))
                if actual == expected:
                    if state.get("sendPresent"):
                        if state.get("sendReady") and state.get("sendPoint"):
                            ready_state = state
                            break
                    else:
                        # 新版 ChatGPT 可能没有可定位的发送按钮，使用 Enter 提交。
                        ready_state = state
                        break
                elif actual:
                    # 可能与页面自动补全/输入法状态有关，稍等后再确认。
                    pass
            time.sleep(self.poll_interval)
        if ready_state is None:
            raise ChatGPTWebError(
                "无法确认 ChatGPT 输入框内容或发送按钮状态"
                "（可能页面改版、发送按钮被遮挡或输入未生效）。"
            )

        baseline = ready_state

        if baseline.get("sendPresent") and baseline.get("sendPoint"):
            self._click_point(conn, baseline["sendPoint"])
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
            except (ChatGPTWebLoginRequired, ChatGPTWebVerificationRequired):
                raise
            except Exception:  # pylint: disable=broad-except
                continue
            if not state:
                continue
            self._check_page_failures(state)

            if not accepted:
                if self._has_new_user_message(baseline, state):
                    accepted = True
                elif time.monotonic() >= accept_deadline:
                    self._send_state_uncertain = True
                    raise ChatGPTWebSubmissionUnconfirmed(
                        "未能确认 ChatGPT 已接收问题（提示词可能仍在输入框或发送失败）。"
                        "为避免重复提问，本次运行不会自动重发。"
                    )
            if not accepted:
                continue
            self._conversation_has_messages = True

            state_url = str(state.get("url") or "")
            if self._is_real_conversation_url(state_url):
                self._conversation_url = state_url
            elif self._conversation_url is None and _host_is_chatgpt(state_url):
                path = self._route_path(state_url)
                if path not in ("", "/", "/new"):
                    self._conversation_url = state_url

            # ChatGPT 会话页会虚拟化旧消息：超过一定长度后 DOM 里的
            # userCount/assistantCount 不再增长。用消息 ID 判断新回复，
            # 否则新消息已经发出却会被误判为“未接收”，进而重复上传。
            assistant = self._find_new_assistant_message(baseline, state)
            if not assistant:
                continue
            reply_text = str(assistant.get("text") or "")
            if not reply_text:
                continue

            generating = bool(state.get("generating"))
            now = time.monotonic()
            if reply_text != last_text or stable_since is None:
                last_text = reply_text
                stable_since = now
            required_stable = 2.0
            if not generating and now - stable_since >= required_stable:
                logger.info("ChatGPT 网页回复完成（%d字）", len(reply_text))
                if not self._is_real_conversation_url(
                    str(self._conversation_url or "")
                ):
                    self._wait_for_real_conversation_url(
                        conn, timeout=12.0
                    )
                return reply_text

        if accepted:
            self._send_state_uncertain = True
            raise ChatGPTWebSubmissionUnconfirmed(
                f"等待 ChatGPT 回复超时（{self.timeout:.0f}秒）。"
                "问题已经发送，为避免重复提问，本次运行不会自动重发。"
                "请先检查 ChatGPT 对话；需要继续时重启程序。"
            )
        self._send_state_uncertain = True
        raise ChatGPTWebSubmissionUnconfirmed(
            "等待 ChatGPT 接收问题时超时。提示词可能已经出现在对话中，"
            "为避免重复提问，本次运行不会自动重发。请先检查 ChatGPT 对话。"
        )

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------
    def ask(self, prompt: str, timeout: Optional[float] = None,
            image_path: Optional[str] = None) -> str:
        """向 ChatGPT 网页发送消息；页面/上传异常时自动重启 Edge 再试一次。"""
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ChatGPTWebError("提示词为空")
        if image_path and not os.path.isfile(os.path.abspath(image_path)):
            raise ChatGPTWebError(f"截图文件不存在：{image_path}")
        if timeout is not None:
            self.timeout = max(1.0, float(timeout))
        if self._send_state_uncertain:
            raise ChatGPTWebSubmissionUnconfirmed(
                "上一次 ChatGPT 消息可能已经发送但未确认回复。"
                "为避免重复提问，当前程序不再自动发送；"
                "请检查 ChatGPT 对话后重启程序再继续。"
            )

        for attempt in range(2):
            try:
                return self._ask_once(
                    prompt, image_path=image_path
                )
            except (
                ChatGPTWebLoginRequired,
                ChatGPTWebVerificationRequired,
                ChatGPTWebSubmissionUnconfirmed,
            ):
                raise
            except Exception as exc:  # pylint: disable=broad-except
                if not self._is_recoverable_page_error(exc):
                    raise
                if attempt >= 1:
                    raise ChatGPTWebPageRecoveryFailed(
                        "ChatGPT 页面/截图上传异常，自动重启 Edge 并新建时间对话后"
                        f"仍然失败：{exc}"
                    ) from exc
                logger.warning(
                    "ChatGPT 页面或截图上传异常：%s。"
                    "开始重启专用 Edge 并新建时间对话重试本题。",
                    exc,
                )
                if not self._restart_browser_for_recovery():
                    raise ChatGPTWebPageRecoveryFailed(
                        "ChatGPT 页面/截图上传异常，自动重启专用 Edge 失败："
                        f"{exc}"
                    ) from exc
        raise ChatGPTWebPageRecoveryFailed(
            "ChatGPT 页面恢复失败"
        )

    def _ask_once(self, prompt: str, timeout: Optional[float] = None,
                  image_path: Optional[str] = None) -> str:
        """向 ChatGPT 网页发送消息（可同时上传截图）并返回完整回复文本。"""
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ChatGPTWebError("提示词为空")
        if image_path and not os.path.isfile(os.path.abspath(image_path)):
            raise ChatGPTWebError(f"截图文件不存在：{image_path}")
        if timeout is not None:
            self.timeout = max(1.0, float(timeout))
        if self._send_state_uncertain:
            raise ChatGPTWebSubmissionUnconfirmed(
                "上一次 ChatGPT 消息可能已经发送但未确认回复。"
                "为避免重复提问，当前程序不再自动发送；"
                "请检查 ChatGPT 对话后重启程序再继续。"
            )

        conn = self._open_connection()
        try:
            self._ensure_chat_page(conn)
            recovered = False
            try:
                state = self._wait_for_ready(conn)
            except ChatGPTConversationUnavailable as exc:
                logger.warning(
                    "当前 ChatGPT 对话无法加载：%s。"
                    "自动新建一个按时间命名的对话继续，避免页面卡死。",
                    exc,
                )
                try:
                    current_state = self._state(conn) or {}
                except Exception:  # pylint: disable=broad-except
                    current_state = {}
                state = self._start_new_chat_session(conn, current_state)
                recovered = True
            else:
                self._check_page_failures(state)
            if not recovered:
                if (
                    self._conversation_has_messages
                    and self._session_chat_ready
                    and self._conversation_url
                ):
                    state = self._wait_for_history_loaded(conn, state)
                if self._force_new_chat:
                    state = self._start_new_chat_session(conn, state)
                elif (
                    self.target_conversation_url
                    and not self._session_chat_ready
                ):
                    try:
                        state = self._prepare_target_conversation(conn, state)
                    except ChatGPTConversationUnavailable as exc:
                        fallback_title = self._timestamp_title()
                        logger.warning(
                            "无法打开指定的 ChatGPT 对话：%s。"
                            "本次将新建对话，并按时间命名为 %s；"
                            "同一次运行的所有截图仍固定走这个新对话。",
                            exc, fallback_title,
                        )
                        state = self._prepare_new_chat(conn, state)
                        self._conversation_url = None
                        self._conversation_has_messages = False
                        self._pending_fallback_title = fallback_title
                    else:
                        self._conversation_url = (
                            self.target_conversation_url
                        )
                        self._conversation_has_messages = bool(
                            (state or {}).get("messages")
                        )
                    self._session_chat_ready = True
                elif self.new_chat_per_session and not self._session_chat_ready:
                    state = self._start_new_chat_session(conn, state)
                else:
                    if not self._session_chat_ready:
                        self._session_chat_ready = True
                        self._remember_current_conversation(state)
                    state = self._prepare_session_reuse(conn, state)
            try:
                return self._submit_and_wait(
                    conn, prompt, state, image_path=image_path
                )
            finally:
                self._maybe_rename_fallback(conn)
        finally:
            conn.close()


__all__ = [
    "CHATGPT_URL",
    "CHATGPT_NEW_CHAT_URL",
    "ChatGPTWebClient",
    "ChatGPTWebError",
    "ChatGPTConversationUnavailable",
    "ChatGPTWebSubmissionUnconfirmed",
    "ChatGPTWebPageRecoveryFailed",
    "ChatGPTWebLoginRequired",
    "ChatGPTWebVerificationRequired",
]
