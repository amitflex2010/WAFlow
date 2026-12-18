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

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split_origins(cls, value):
        if isinstance(value, str):
            return [o.strip() for o in value.split(",") if o.strip()]
        return value


settings = Settings()  # type: ignore[call-arg]
