"""테스트용 가짜 AI 엔진(llama-server 대신). 받은 글의 첫 줄을 그대로 돌려준다.

python fake_engine.py <포트> <모델 이름>
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 11435
MODEL = sys.argv[2] if len(sys.argv) > 2 else "fake"


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: dict, status: int = 200) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send({"status": "ok"})
        elif self.path == "/v1/models":
            self._send({"object": "list", "data": [{"id": MODEL, "object": "model"}]})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        if self.path != "/v1/chat/completions":
            self._send({"error": "not found"}, 404)
            return
        user = next((m.get("content", "") for m in payload.get("messages", []) if m.get("role") == "user"), "")
        self._send(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "가짜 엔진 답: " + user.splitlines()[0][:80] if user else "가짜 엔진 답",
                        }
                    }
                ],
                "model": MODEL,
            }
        )

    def log_message(self, *_args) -> None:
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
