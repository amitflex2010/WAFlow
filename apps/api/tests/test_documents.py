import uuid

import pytest
from conftest import PASSWORD
from document_helpers import pdf, plain_zip, upload, word
from sqlalchemy import text

from app.core.context import tenant_session
from app.integrations import storage
from app.services import documents

URL = "/api/v1/documents"


@pytest.fixture
def owner(client, register, login):
    tenant = register()["tenant_id"]
    login()
    return tenant


def scalar(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        return context.db.execute(text(sql)).scalar()


@pytest.mark.parametrize(
    "name, data",
    [
        ("menu.pdf", pdf("Haircut 300")),
        ("menu.docx", word("Haircut 300")),
        ("menu.txt", b"Haircut 300"),
        ("menu.csv", b"service,price\nhaircut,300\n"),
    ],
)
def test_each_supported_type_is_accepted_and_queued(client, owner, jobs, name, data):
    response = upload(client, name, data)

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["filename"], body["status"], body["size_bytes"]) == (name, "processing", len(data))
    assert [d["id"] for d in client.get(URL).json()] == [body["id"]]
    assert storage.read(f"tenants/{owner}/{body['id']}") == data
    assert jobs.queued == [("documents.ingest", (uuid.UUID(body["id"]), uuid.UUID(owner)))]


@pytest.mark.parametrize(
    "name, data",
    [
        ("virus.exe", b"MZ\x90\x00\x03\x00"),
        ("page.html", b"<html></html>"),
        ("fake.pdf", b"\x00\x01\x02\x03"),
        ("archive.docx", plain_zip("hello.txt", "hi")),
        ("binary.txt", b"abc\x00def"),
        ("latin.txt", "café".encode("latin-1")),
    ],
)
def test_anything_else_is_refused(client, owner, name, data):
    response = upload(client, name, data)

    assert (response.status_code, response.json()["code"]) == (415, "unsupported_type")


def test_empty_large_and_repeated_files_are_refused(client, owner, monkeypatch):
    assert upload(client, "a.txt", b"").json()["code"] == "empty_file"
    monkeypatch.setattr(documents, "MAX_BYTES", 10)
    assert upload(client, "a.txt", b"x" * 11).status_code == 413
    assert upload(client, "a.txt", b"short").status_code == 201
    again = upload(client, "b.txt", b"short")
    assert (again.status_code, again.json()["code"]) == (409, "already_uploaded")


@pytest.mark.parametrize("limit, value", [("MAX_DOCUMENTS", 1), ("MAX_TOTAL_BYTES", 8)])
def test_a_tenant_has_a_limit(client, owner, monkeypatch, limit, value):
    monkeypatch.setattr(documents, limit, value)
    assert upload(client, "a.txt", b"first").status_code == 201

    response = upload(client, "b.txt", b"second")

    assert (response.status_code, response.json()["code"]) == (409, "knowledge_full")


def test_a_request_far_over_the_limit_is_refused_before_it_is_read(client, owner):
    response = upload(client, "a.txt", b"x" * (documents.MAX_BYTES + 200_000))

    assert (response.status_code, response.json()["code"]) == (413, "file_too_large")


def test_a_filename_cannot_choose_where_the_file_goes(client, owner):
    body = upload(client, "../../../etc/passwd.txt", b"hello").json()

    assert body["filename"] == "passwd.txt"
    assert storage.read(f"tenants/{owner}/{body['id']}") == b"hello"
    # The test client escapes control characters itself, so the cleaning is checked directly.
    assert documents._safe_name("..\\up\\pass\x07wd.txt") == "passwd.txt"


def test_deleting_removes_the_file_and_the_record(client, owner):
    document = upload(client, "a.txt", b"hello").json()["id"]

    assert client.delete(f"{URL}/{document}").status_code == 204

    assert client.get(URL).json() == []
    assert client.delete(f"{URL}/{document}").status_code == 404
    with pytest.raises(FileNotFoundError):
        storage.read(f"tenants/{owner}/{document}")
    assert upload(client, "a.txt", b"hello").status_code == 201


def test_another_tenant_cannot_see_or_touch_a_document(client, owner, register, login):
    document = upload(client, "a.txt", b"hello").json()["id"]
    register("rival@example.com", "Rival")
    login("rival@example.com")

    assert client.get(URL).json() == []
    assert client.delete(f"{URL}/{document}").status_code == 404
    assert client.post(f"{URL}/{document}/reindex").status_code == 404
    assert upload(client, "a.txt", b"hello").status_code == 201
    assert scalar(owner, "select count(*) from documents") == 1


@pytest.mark.parametrize("role, read, manage", [("manager", 200, 403), ("agent", 403, 403), ("viewer", 403, 403)])
def test_roles(client, owner, outbox, role, read, manage):
    client.post("/api/v1/tenant/invitations", json={"email": "p@example.com", "role": role})
    token = outbox[-1][2].split("token=")[1].split()[0]
    client.cookies.clear()
    client.post("/api/v1/auth/accept-invitation", json={"token": token, "full_name": "P", "password": PASSWORD})

    assert client.get(URL).status_code == read
    assert upload(client, "a.txt", b"hello").status_code == manage
