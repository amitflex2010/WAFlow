"""Stands in for OpenAI and Meta during drills. POST /mode {"llm": "down"} makes one of them fail."""

import json
import re
import time
import uuid
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODE = {"llm": "ok", "meta": "ok", "delay_ms": 300}  # a real model takes longer than this


def words(text: str, size: int) -> list[float]:
    """Texts that share words point the same way, so search finds something."""
    vector = [0.0] * size
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        vector[zlib.crc32(word.encode()) % size] += 1.0
    length = sum(v * v for v in vector) ** 0.5
    return [v / length for v in vector] if length else [1.0] + [0.0] * (size - 1)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): ...

    def answer(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if MODE["meta"] == "down":
            return self.answer(503, {"error": {"message": "down"}})
        number = self.path.split("?")[0].rsplit("/", 1)[-1]
        self.answer(200, {"id": number, "display_phone_number": "+1 555 0100", "verified_name": "Drill Shop"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if self.path == "/mode":
            MODE.update({k: v for k, v in body.items() if k in MODE})
            return self.answer(200, MODE)
        if self.path.startswith("/meta/"):
            if MODE["meta"] == "down":
                return self.answer(503, {"error": {"message": "down"}})
            if self.path.endswith("/subscribed_apps"):
                return self.answer(200, {"success": True})
            return self.answer(200, {"messages": [{"id": f"wamid.drill.{uuid.uuid4().hex}"}]})
        if MODE["llm"] == "down":
            return self.answer(503, {"error": {"type": "server_error"}})
        time.sleep(MODE["delay_ms"] / 1000)
        if self.path.endswith("/embeddings"):
            data = [{"index": i, "embedding": words(t, body["dimensions"])} for i, t in enumerate(body["input"])]
            return self.answer(200, {"model": body["model"], "data": data, "usage": {"prompt_tokens": 5 * len(data)}})
        asked = body["response_format"]["json_schema"]["name"]
        if asked == "verdict":
            answer = {"verdict": "supported", "reason": "Stand-in grader."}
        else:
            answer = {
                "intent": "faq",
                "action": "reply",
                "reply_text": "The chair costs 6499 rupees.",
                "handoff_reason": None,
                "knowledge": "answered",
            }
        self.answer(
            200,
            {
                "model": "drill-model",
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 60},
            },
        )


ThreadingHTTPServer(("0.0.0.0", 8060), Handler).serve_forever()
