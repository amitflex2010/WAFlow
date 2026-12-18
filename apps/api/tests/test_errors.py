import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.core.errors import ApiError, install_error_handlers
from app.main import app
from app.middleware.request_log import log_request


class Body(BaseModel):
    password: str = Field(min_length=10)


@pytest.fixture
def probe():
    probe = FastAPI()
    probe.middleware("http")(log_request)
    install_error_handlers(probe)

    @probe.get("/refused")
    def refused():
        raise ApiError(409, "slug_taken", "That name is taken.", {"field": "slug"})

    @probe.post("/validated")
    def validated(body: Body):
        return body

    @probe.get("/crash")
    def crash():
        raise RuntimeError("internal detail")

    return TestClient(probe, raise_server_exceptions=False)


def test_unknown_route_has_the_standard_shape():
    response = TestClient(app).get("/nowhere")

    assert response.status_code == 404
    body = response.json()
    assert set(body) == {"code", "message", "details", "correlation_id"}
    assert body["code"] == "not_found"
    assert body["correlation_id"] == response.headers["X-Request-ID"]


def test_api_error_keeps_its_code_and_details(probe):
    response = probe.get("/refused")

    assert response.status_code == 409
    assert response.json()["code"] == "slug_taken"
    assert response.json()["details"] == {"field": "slug"}


def test_invalid_input_names_the_field_without_repeating_the_value(probe):
    response = probe.post("/validated", json={"password": "hunter2"})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"][0]["field"] == "password"
    assert "hunter2" not in response.text


def test_a_crash_answers_in_the_same_shape_without_internals(probe):
    response = probe.get("/crash")

    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert response.json()["correlation_id"] == response.headers["X-Request-ID"]
    assert "internal detail" not in response.text
