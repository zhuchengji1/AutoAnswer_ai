"""Chrome DevTools Protocol 的最小客户端（只用标准库）。

用于连接以 `--remote-debugging-port` 启动的 Chrome/Edge，不依赖 selenium、
playwright 等额外包。这里只实现本项目需要的文本帧、ping/pong 和
`Runtime.evaluate` / `Input.*` / `Page.navigate`。
"""

import base64
import hashlib
import json
import os
import socket
import struct
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_HTTP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class CDPError(RuntimeError):
    """调试端口/WebSocket 通信错误。"""


def http_json(base_url: str, path: str, timeout: float = 3.0,
              method: str = "GET") -> Any:
    """访问调试端口上的一个 JSON 端点（例如 /json/list）。"""
    url = base_url.rstrip("/") + path
    request = urllib.request.Request(
        url, method=method, headers={"Accept": "application/json"}
    )
    with _HTTP_OPENER.open(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


class CDPWebSocket:
    """只实现 CDP 需要的最小 WebSocket 客户端（文本帧、ping/pong）。"""

    def __init__(self, url: str, timeout: float = 3.0):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "ws" or not parsed.hostname:
            raise CDPError(f"unsupported websocket url: {url}")
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        self._sock = socket.create_connection(
            (parsed.hostname, port), timeout=timeout
        )
        self._closed = False
        self._msg_id = 0
        self._buffer = b""
        self._recv_buffer = bytearray()
        try:
            self._handshake(parsed, port, path, timeout)
        except Exception:
            try:
                self._sock.close()
            except OSError:
                pass
            raise

    def _handshake(self, parsed: urllib.parse.SplitResult, port: int,
                   path: str, timeout: float) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        host_header = parsed.hostname if parsed.port in (None, 80) else (
            f"{parsed.hostname}:{port}"
        )
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.settimeout(timeout)
        self._sock.sendall(request.encode("ascii"))
        while b"\r\n\r\n" not in self._buffer:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise CDPError("websocket handshake closed")
            self._buffer += chunk
            if len(self._buffer) > 1024 * 1024:
                raise CDPError("websocket handshake response too large")
        head, self._buffer = self._buffer.split(b"\r\n\r\n", 1)
        lines = head.decode("iso-8859-1", errors="replace").split("\r\n")
        if not lines or " 101 " not in lines[0]:
            raise CDPError("websocket handshake failed: " + lines[0])
        accept = base64.b64encode(
            hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        response_headers = {}
        for line in lines[1:]:
            if ":" in line:
                name, value = line.split(":", 1)
                response_headers[name.strip().lower()] = value.strip()
        if response_headers.get("sec-websocket-accept") != accept:
            raise CDPError("websocket handshake accept mismatch")

    def _read_exact(self, size: int) -> bytes:
        while len(self._recv_buffer) < size:
            missing = size - len(self._recv_buffer)
            chunk = self._sock.recv(min(max(65536, missing), 1024 * 1024))
            if not chunk:
                raise CDPError("websocket connection closed")
            self._recv_buffer.extend(chunk)
        data = bytes(self._recv_buffer[:size])
        del self._recv_buffer[:size]
        return data

    def _send_frame(self, opcode: int, payload: bytes = b"") -> None:
        if self._closed:
            raise CDPError("websocket is closed")
        header = bytearray([0x80 | opcode])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack(">H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack(">Q", length))
        mask = os.urandom(4)
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def _read_message(self) -> str:
        fragments = bytearray()
        while True:
            first, second = self._read_exact(2)
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            payload = self._read_exact(length)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))

            if opcode == 0x9:  # ping
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode == 0x8:  # close
                self._closed = True
                raise CDPError("websocket closed by browser")
            if opcode in (0x0, 0x1, 0x2):
                if opcode in (0x1, 0x2):
                    fragments = bytearray(payload)
                else:
                    fragments.extend(payload)
                if fin:
                    return fragments.decode("utf-8", errors="replace")

    def call(self, method: str, params: Optional[Dict] = None,
             timeout: float = 10.0) -> Dict:
        if self._closed:
            raise CDPError("websocket is closed")
        self._msg_id += 1
        message_id = self._msg_id
        self._send_frame(
            0x1,
            json.dumps(
                {"id": message_id, "method": method, "params": params or {}},
                ensure_ascii=False,
            ).encode("utf-8"),
        )
        deadline = time.monotonic() + timeout
        self._sock.settimeout(timeout)
        while time.monotonic() < deadline:
            raw = self._read_message()
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if obj.get("id") != message_id:
                continue
            if "error" in obj:
                raise CDPError(f"{method}: {obj['error']}")
            return obj.get("result", {})
        raise TimeoutError(f"CDP {method} timed out")

    def close(self) -> None:
        if not self._closed:
            try:
                self._send_frame(0x8)
            except Exception:  # pylint: disable=broad-except
                pass
        self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass


__all__ = ["CDPError", "CDPWebSocket", "http_json"]
