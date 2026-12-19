"""Send signed WhatsApp events at a steady rate and report how quickly they were acknowledged.

python -I load.py MESSAGES PER_SECOND
"""

import hashlib
import hmac
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

URL = "http://api:8000/api/v1/webhooks/meta/whatsapp"
SECRET = b"drill-app-secret"
count, rate = int(sys.argv[1]), float(sys.argv[2])
run = int(time.time())


def send(i: int) -> tuple[int, float]:
    wait = started + i / rate - time.time()
    if wait > 0:
        time.sleep(wait)
    sender = f"9198{run % 10000:04d}{i:05d}"
    message = {
        "id": f"load.{run}.{i}",
        "type": "text",
        "text": {"body": "What is the price of the office chair?"},
        "timestamp": str(int(time.time())),
        "from": sender,
        "from_user_id": f"IN.{sender}",
    }
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "111"}, "messages": [message]}
    raw = json.dumps({"entry": [{"id": "900", "changes": [{"field": "messages", "value": value}]}]}).encode()
    signature = "sha256=" + hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
    before = time.perf_counter()
    response = client.post(URL, content=raw, headers={"X-Hub-Signature-256": signature})
    return response.status_code, (time.perf_counter() - before) * 1000


client = httpx.Client(timeout=30, limits=httpx.Limits(max_connections=50))
started = time.time()
with ThreadPoolExecutor(50) as pool:
    results = list(pool.map(send, range(count)))
took = sorted(ms for _, ms in results)
refused = sum(1 for status, _ in results if status != 200)
print(
    f"sent={count} over={time.time() - started:.1f}s refused={refused}"
    f" ack_p50={took[len(took) // 2]:.0f}ms ack_p95={took[int(len(took) * 0.95) - 1]:.0f}ms ack_max={took[-1]:.0f}ms"
)
