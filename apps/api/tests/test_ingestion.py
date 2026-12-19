import uuid

import pytest
from document_helpers import pdf, upload, word
from sqlalchemy import text

from app.core.context import tenant_session
from app.services import extraction
from app.workers import tasks

URL = "/api/v1/documents"


@pytest.fixture
def owner(client, register, login):
    tenant = register()["tenant_id"]
    login()
    return tenant


def rows(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        return [tuple(r) for r in context.db.execute(text(sql)).all()]


def add(client, jobs, name="a.txt", data=b"We open at ten."):
    document = upload(client, name, data).json()["id"]
    jobs.run()
    return document


def state(client):
    return [(d["status"], d["error_message"]) for d in client.get(URL).json()]


def content(tenant_id):
    return " ".join(r[0] for r in rows(tenant_id, "select content from document_chunks order by chunk_index"))


@pytest.mark.parametrize(
    "name, data, expected",
    [
        ("a.pdf", pdf("Haircut costs 300", "Open daily"), "Haircut costs 300"),
        ("a.docx", word("Prices", table=[["Haircut", "300"]]), "Haircut | 300"),
        ("a.txt", "Haircut ₹300".encode(), "Haircut ₹300"),
        ("a.csv", b"service,price\nhaircut,300\nshave,\n", "service: haircut; price: 300"),
    ],
)
def test_a_document_is_read_indexed_and_metered(client, owner, jobs, llm, name, data, expected):
    add(client, jobs, name, data)

    assert state(client) == [("ready", None)]
    assert expected in content(owner)
    assert llm.embedded[0]["dimensions"] == 1536
    assert rows(owner, "select kind, key_source, input_tokens > 0, document_id is not null from llm_usage") == [
        ("embedding", "shared", True, True)
    ]


def test_long_text_is_cut_into_overlapping_pieces():
    words = " ".join(f"w{i}" for i in range(2000))

    pieces = extraction.chunks(words)

    assert len(pieces) > 5 and all(len(p) <= 1200 for p in pieces)
    assert pieces[0].split()[-1] in pieces[1]
    assert all(f"w{i}" in " ".join(pieces).split() for i in range(2000))


@pytest.mark.parametrize(
    "name, data, reason",
    [
        ("scan.pdf", pdf(), "No readable text"),
        ("broken.pdf", b"%PDF-1.4 nonsense", "could not be read"),
        ("blank.txt", b"   \n  ", "No readable text"),
    ],
)
def test_a_file_without_usable_text_fails_with_a_reason(client, owner, jobs, llm, name, data, reason):
    add(client, jobs, name, data)

    [(status, message)] = state(client)
    assert status == "failed" and reason in message
    assert llm.embedded == [] and content(owner) == ""


@pytest.mark.parametrize("limit, data", [("MAX_TEXT", b"x" * 50), ("MAX_CSV_ROWS", b"a\n1\n2\n3\n")])
def test_too_much_content_fails(client, owner, jobs, monkeypatch, limit, data):
    monkeypatch.setattr(extraction, limit, 2)

    add(client, jobs, "a.csv", data)

    assert state(client)[0][0] == "failed"


def test_a_word_file_that_unpacks_huge_is_not_opened(client, owner, jobs, monkeypatch):
    monkeypatch.setattr(extraction, "MAX_UNPACKED", 100)

    add(client, jobs, "a.docx", word("hello"))

    assert state(client)[0][0] == "failed"


def test_a_busy_provider_is_tried_three_times(client, owner, jobs, llm):
    llm.embed_error = (500, "server_error")
    add(client, jobs)
    assert state(client) == [("processing", None)]

    jobs.run()
    jobs.run()

    assert state(client)[0][0] == "failed"
    assert len(llm.embedded) == 3 and jobs.queued == []
    llm.embed_error = None
    document = client.get(URL).json()[0]["id"]
    assert client.post(f"{URL}/{document}/reindex").status_code == 200
    jobs.run()
    assert state(client) == [("ready", None)]


def test_a_refused_key_fails_at_once_with_a_reason(client, owner, jobs, llm):
    llm.embed_error = (401, "invalid_api_key")

    add(client, jobs)

    [(status, message)] = state(client)
    assert status == "failed" and "key" in message
    assert len(llm.embedded) == 1


def test_indexing_again_replaces_the_pieces(client, owner, jobs):
    document = add(client, jobs)

    client.post(f"{URL}/{document}/reindex")
    jobs.run()

    assert rows(owner, "select count(*) from document_chunks") == [(1,)]


def test_a_document_deleted_while_being_read_leaves_nothing(client, owner, jobs, llm):
    document = upload(client, "a.txt", b"We open at ten.").json()["id"]
    llm.during_call = None
    original = llm.embed

    def delete_then_answer(body):
        assert client.delete(f"{URL}/{document}").status_code == 204
        return original(body)

    llm.embed = delete_then_answer
    jobs.run()

    assert rows(owner, "select count(*) from documents") == [(0,)]
    assert rows(owner, "select count(*) from document_chunks") == [(0,)]


def test_a_finished_job_run_again_does_nothing(client, owner, jobs, llm):
    document = add(client, jobs)

    tasks.ingest.run(document, owner)

    assert len(llm.embedded) == 1


def test_a_stuck_document_is_queued_again(client, owner, jobs, owner_engine):
    document = upload(client, "a.txt", b"We open at ten.").json()["id"]
    jobs.queued.clear()
    with owner_engine.begin() as connection:
        connection.execute(text("alter table documents disable row level security"))
        connection.execute(text("update documents set updated_at = now() - interval '10 minutes'"))
        connection.execute(text("alter table documents enable row level security"))

    tasks.sweep.run()

    assert jobs.queued == [("documents.ingest", (uuid.UUID(document), uuid.UUID(owner)))]
