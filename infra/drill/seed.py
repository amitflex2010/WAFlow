"""Fill the drill stack: a super admin, one business with a document and an active assistant.

Run inside the drill network, after creating the super admin (see the runbook).
"""

import os
import time

import httpx

API = "http://api:8000/api/v1"
ADMIN, OWNER = "drill-admin@example.com", "drill-owner@example.com"
PASSWORD = os.environ["DRILL_PASSWORD"]
DOCUMENT = b"Price list\n\nErgonomic office chair: 6499 rupees.\nStanding desk: 12999 rupees.\n"


def signed_in(email: str, password: str) -> httpx.Client:
    client = httpx.Client(base_url=API, timeout=30)
    client.post("/auth/login", json={"email": email, "password": password}).raise_for_status()
    return client


admin = signed_in(ADMIN, PASSWORD)
created = admin.post(
    "/platform/tenants",
    json={
        "name": "Drill Shop",
        "admin": {"full_name": "Drill Owner", "email": OWNER, "password": "temporary " + PASSWORD},
        "whatsapp": {"waba_id": "900", "phone_number_id": "111", "access_token": "drill-token-not-real"},
    },
)
created.raise_for_status()
owner = signed_in(OWNER, "temporary " + PASSWORD)
change = {"current_password": "temporary " + PASSWORD, "new_password": PASSWORD}
owner.post("/auth/change-password", json=change).raise_for_status()
owner = signed_in(OWNER, PASSWORD)
owner.post("/documents", files={"file": ("Prices.txt", DOCUMENT, "text/plain")}).raise_for_status()
for _ in range(60):
    if owner.get("/documents").json()[0]["status"] == "ready":
        break
    time.sleep(1)
else:
    raise SystemExit("The document was not indexed.")
agent = owner.post("/agents", json={"name": "Assistant", "system_prompt": "Answer from the documents."})
agent.raise_for_status()
owner.post(f"/agents/{agent.json()['id']}/activate", json={}).raise_for_status()
print("Seeded.")
