from fastapi import FastAPI

from app.api import health
from app.api.v1 import (
    agents,
    auth,
    billing,
    conversations,
    documents,
    model_key,
    platform,
    quality,
    tenant,
    webhooks,
    whatsapp,
)
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.middleware.origin import check_origin
from app.middleware.request_log import log_request
from app.middleware.security_headers import security_headers
from app.middleware.upload_limit import limit_upload

configure_logging()

app = FastAPI(title="WAFlow AI")
# The last middleware added runs first, so refused requests are logged too.
app.middleware("http")(limit_upload)
app.middleware("http")(check_origin)
app.middleware("http")(log_request)
app.middleware("http")(security_headers)
install_error_handlers(app)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(tenant.router)
app.include_router(platform.router)
app.include_router(billing.router)
app.include_router(quality.knowledge)
app.include_router(quality.evals)
app.include_router(webhooks.router)
app.include_router(whatsapp.router)
app.include_router(conversations.router)
app.include_router(agents.router)
app.include_router(model_key.router)
app.include_router(documents.router)
