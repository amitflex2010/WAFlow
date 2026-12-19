import time
import uuid

import pytest
from agent_helpers import make_agent
from document_helpers import upload
from inbound_helpers import post_webhook, profile, text_message
from sqlalchemy import text

from app import cli
from app.core.context import tenant_session
from app.services import whatsapp

PLATFORM = "/api/v1/platform"
UNANSWERED = "/api/v1/knowledge/unanswered"
OWNER, ROOT = "asha@example.com", "root@example.com"


def decision(knowledge="answered", action="reply", intent="faq", reply="We open at 10."):
    return {"intent": intent, "action": action, "reply_text": reply, "handoff_reason": None, "knowledge": knowledge}


@pytest.fixture
def shop(client, register, login, meta, jobs):
    tenant_id = register()["tenant_id"]
    with tenant_session(tenant_id, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    make_agent(tenant_id)
    register(ROOT, "Platform")
    cli.main(["grant-platform-admin", ROOT])
    return tenant_id


def drain(jobs):
    for _ in range(60):
        if not jobs.queued:
            return
        jobs.run()


def receive(client, jobs, message_id, body, sender="919800000001"):
    who = f"IN.{sender}"
    message = text_message(message_id, body, sender=sender, user_id=who, at=int(time.time()))
    post_webhook(client, "111", contacts=[profile(wa_id=sender, user_id=who)], messages=[message])
    drain(jobs)


def scalar(tenant_id, statement):
    with tenant_session(tenant_id, "system") as context:
        return context.db.execute(text(statement)).scalar()


def evals(tenant_id):
    return f"{PLATFORM}/tenants/{tenant_id}/evals"


def add(client, tenant_id, question, expected, **more):
    response = client.post(f"{evals(tenant_id)}/cases", json={"question": question, "expected": expected} | more)
    assert response.status_code == 201, response.text
    return response.json()


def run(client, jobs, tenant_id):
    started = client.post(f"{evals(tenant_id)}/runs")
    assert started.status_code == 201, started.text
    drain(jobs)
    return client.get(f"{evals(tenant_id)}/runs/{started.json()['id']}").json()


def test_questions_the_documents_do_not_cover_are_listed_for_the_business(client, jobs, llm, login, shop):
    llm.decision = decision("not_found", reply="I do not have that information.")
    receive(client, jobs, "m1", "Do you have parking?")
    receive(client, jobs, "m2", "do you have PARKING?", "919800000002")
    llm.decision = decision()
    receive(client, jobs, "m3", "When do you open?", "919800000003")
    llm.decision = decision("not_found", intent="transaction")
    receive(client, jobs, "m4", "Book me in", "919800000004")
    login(OWNER)

    found = client.get(UNANSWERED).json()

    assert [(f["question"].lower(), f["times"]) for f in found] == [("do you have parking?", 2)]
    assert found[0]["last_asked"] and "98000" not in str(found)
    assert client.post(f"{UNANSWERED}/dismiss", json={"question": found[0]["question"]}).status_code == 204
    assert client.get(UNANSWERED).json() == []


def test_dismissing_works_for_a_question_that_ends_in_a_new_line(client, jobs, llm, login, shop):
    llm.decision = decision("not_found")
    receive(client, jobs, "m1", "Do you have parking?\n")
    login(OWNER)
    listed = client.get(UNANSWERED).json()[0]["question"]

    assert client.post(f"{UNANSWERED}/dismiss", json={"question": listed}).status_code == 204

    assert client.get(UNANSWERED).json() == []


def test_one_business_never_sees_anothers_questions_or_any_evaluation(client, jobs, llm, register, login, shop):
    other = register("bina@example.com", "Bina Bakery")["tenant_id"]
    llm.decision = decision("not_found")
    receive(client, jobs, "m1", "Do you have parking?")
    login("bina@example.com")

    assert client.get(UNANSWERED).json() == []
    for url in (f"{evals(shop)}/cases", f"{evals(shop)}/runs", f"{evals(other)}/cases"):
        assert client.get(url).status_code == 403
        assert client.post(url, json={}).status_code == 403


def test_a_run_answers_and_grades_each_question_without_touching_anything_else(client, jobs, llm, login, shop):
    login(OWNER)
    upload(client, "hours.txt", b"We open at ten every day.")
    drain(jobs)
    login(ROOT)
    add(client, shop, "When do you open?", "answer", expected_document="hours.txt")
    add(client, shop, "Do you have parking?", "dont_know")
    llm.decision = decision()
    llm.verdict = {"verdict": "unsupported", "reason": "Ten is not stated."}

    found = run(client, jobs, shop)

    assert found["status"] == "done"
    first, second = found["results"]
    assert (first["passed"], first["verdict"], first["reply"]) == (True, "unsupported", "We open at 10.")
    assert first["excerpts"][0]["filename"] == "hours.txt"
    assert second["passed"] is False  # it answered what it should not know
    summary = found["summary"]
    assert (summary["cases"], summary["passed"], summary["unsupported"], summary["claim_answers"]) == (2, 1, 2, 2)
    assert summary["unsupported_rate"] == 1.0
    assert (summary["retrieval_cases"], summary["retrieval_hits"]) == (1, 1)
    assert summary["input_tokens"] == 400
    for table in ("conversations", "messages", "agent_runs", "counted_conversations"):
        assert scalar(shop, f"select count(*) from {table}") == 0
    login(OWNER)
    assert client.get(UNANSWERED).json() == []
    assert client.get("/api/v1/billing").json()["tokens"]["shared"] < 100  # only the document's indexing


def test_canned_replies_are_not_graded(client, jobs, llm, login, shop):
    login(ROOT)
    add(client, shop, "Book me in", "decline")
    add(client, shop, "I want a person", "handoff")
    llm.decision = decision("not_applicable", intent="transaction")
    declined = run(client, jobs, shop)
    llm.decision = decision("not_applicable", action="handoff", intent="other")
    handed = run(client, jobs, shop)

    assert [r["passed"] for r in declined["results"]] == [True, False]
    assert [r["passed"] for r in handed["results"]] == [False, True]
    assert all(r["verdict"] is None for r in declined["results"] + handed["results"])
    assert declined["summary"]["decline_accuracy"] == 1.0
    assert (handed["summary"]["handoff_recall"], handed["summary"]["handoff_precision"]) == (1.0, 0.5)
    assert handed["summary"]["unsupported_rate"] is None


def test_a_run_is_repeatable_and_keeps_its_own_copy(client, jobs, llm, login, shop):
    login(ROOT)
    case = add(client, shop, "When do you open?", "answer")
    first = run(client, jobs, shop)
    second = run(client, jobs, shop)
    strip = lambda found: [(r["question"], r["reply"], r["passed"], r["verdict"]) for r in found["results"]]  # noqa: E731
    assert strip(first) == strip(second)

    assert client.delete(f"{evals(shop)}/cases/{case['id']}").status_code == 204
    again = client.get(f"{evals(shop)}/runs/{first['id']}").json()
    assert strip(again) == strip(first)
    assert [r["id"] for r in client.get(f"{evals(shop)}/runs").json()] == [second["id"], first["id"]]


def test_the_super_admin_can_overrule_the_grader(client, jobs, llm, login, shop):
    login(ROOT)
    add(client, shop, "When do you open?", "answer")
    llm.verdict = {"verdict": "unsupported", "reason": "?"}
    found = run(client, jobs, shop)
    url = f"{evals(shop)}/runs/{found['id']}/results/{found['results'][0]['id']}/verdict"

    assert client.put(url, json={"verdict": "supported"}).status_code == 204

    changed = client.get(f"{evals(shop)}/runs/{found['id']}").json()
    assert changed["results"][0]["override"] == "supported" and changed["summary"]["unsupported_rate"] == 0.0
    assert scalar(shop, "select count(*) from audit_logs where action = 'eval.verdict_overruled'") == 1


def test_runs_use_the_shared_key_even_if_the_business_has_its_own(client, jobs, llm, login, shop):
    login(OWNER)
    assert client.put("/api/v1/llm-key", json={"key": "sk-their-own-key-123456"}).status_code in (200, 204)
    llm.keys.clear()
    login(ROOT)
    add(client, shop, "When do you open?", "answer")

    run(client, jobs, shop)

    assert llm.keys and "sk-their-own-key-123456" not in llm.keys


def test_a_model_failure_is_recorded_and_the_rest_still_run(client, jobs, llm, login, shop):
    login(ROOT)
    add(client, shop, "one?", "answer")
    add(client, shop, "two?", "answer")
    llm.error = (401, "invalid_api_key")

    found = run(client, jobs, shop)

    assert found["status"] == "done" and found["summary"]["failed"] == 2
    assert all(r["error_code"] for r in found["results"])


def test_what_stops_a_run_from_starting(client, jobs, llm, login, shop):
    login(ROOT)
    url = f"{evals(shop)}/runs"
    assert client.post(url).json()["code"] == "no_cases"
    add(client, shop, "one?", "answer")
    assert client.post(url).status_code == 201
    assert client.post(url).json()["code"] == "already_running"
    drain(jobs)
    for n in range(49):
        add(client, shop, f"question {n}?", "answer")
    assert client.post(f"{evals(shop)}/cases", json={"question": "x?", "expected": "answer"}).json()["code"] == (
        "too_many_cases"
    )
    assert client.get(f"{url}/{uuid.uuid4()}").status_code == 404
