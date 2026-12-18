from fastapi import FastAPI

from app.api import health
from app.core.logging import configure_logging
from app.middleware.request_log import log_request

configure_logging()

app = FastAPI(title="WAFlow AI")
app.middleware("http")(log_request)
app.include_router(health.router)
