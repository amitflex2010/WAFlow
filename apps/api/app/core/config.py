from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    # Only migrations and tests are given this.
    owner_database_url: str | None = None
    redis_url: str


settings = Settings()  # type: ignore[call-arg]
