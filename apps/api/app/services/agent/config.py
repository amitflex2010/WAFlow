"""What a business may configure about its assistant."""

from pydantic import BaseModel, ConfigDict, Field


class PolicyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_facts: str = Field(default="", max_length=8000)
    handoff_message: str = Field(
        default="Thanks. I am passing this to a member of our team, who will reply here.", min_length=1, max_length=1000
    )
    fallback_message: str = Field(
        default="Sorry, I cannot answer right now. A member of our team will reply here.", min_length=1, max_length=1000
    )
    max_output_tokens: int = Field(default=1000, ge=100, le=4000)
    history_messages: int = Field(default=10, ge=1, le=20)
