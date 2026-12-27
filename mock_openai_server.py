"""本地 OpenAI 兼容 mock 服务，仅用于验证 AutoAnswer_ai 的调用链路。"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            payload = {}
        user_text = ""
        for message in payload.get("messages", []):
            if message.get("role") == "user":
                user_text = message.get("content", "")
        if "风能" in user_text:
            content = "答案：B\n解析：风能属于可再生能源，煤炭、石油、天然气均为化石能源。"
        else:
            content = "答案：A\n解析：mock 测试答案。"
        response = {
            "id": "chatcmpl-mock",
            "object": "chat.completion",
            "created": 0,
            "model": payload.get("model", "mock-model"),
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
        body = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print("mock:", fmt % args)


if __name__ == "__main__":
    print("mock OpenAI server on http://127.0.0.1:8766/v1")
    ThreadingHTTPServer(("127.0.0.1", 8766), Handler).serve_forever()
