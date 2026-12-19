from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode


class Settings(BaseSettings):
    database_url: str
    # Only migrations, the admin command and tests are given this.
    owner_database_url: str | None = None
    redis_url: str
    allowed_origins: Annotated[list[str], NoDecode] = ["http://localhost:5200"]
    cookie_secure: bool = True
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    # A second tab may present the token the first one has just replaced.
    refresh_grace_seconds: int = 10
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    mail_from: str = "WAFlow AI <no-reply@waflow.local>"
    app_url: str = "http://localhost:5200"

    # Encrypts stored provider tokens. Production keeps them in a secrets manager instead.
    encryption_key: str = ""
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    meta_graph_api_version: str = "v27.0"
    meta_graph_api_base_url: str = "https://graph.facebook.com"
    # Without a key and a model no assistant replies.
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    llm_reasoning_effort: str = ""
    # Uploaded documents. Production keeps them in S3 instead.
    storage_dir: str = "/data/uploads"
    # Its vectors must have 1536 numbers; changing it means indexing documents again.
    embedding_model: str = "text-embedding-3-small"

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split_origins(cls, value):
        if isinstance(value, str):
            return [o.strip() for o in value.split(",") if o.strip()]
        return value


settings = Settings()  # type: ignore[call-arg]
