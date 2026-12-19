import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.agent.config import PolicyConfig

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
Model = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:-]{1,100}$")]


class AgentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    system_prompt: Prompt
    policy: PolicyConfig = Field(default_factory=PolicyConfig)
    default_model: Model | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)


class AgentPatch(BaseModel):
    """Only what is sent changes."""

    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    system_prompt: Prompt | None = None
    policy: PolicyConfig | None = None
    default_model: Model | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    status: Literal["inactive"] | None = None


class Activate(BaseModel):
    version: int | None = None


class VersionOut(BaseModel):
    version: int
    system_prompt: str
    policy: PolicyConfig


class AgentOut(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    default_model: str | None
    temperature: float | None
    active_version: int | None
    latest: VersionOut


class TestIn(BaseModel):
    message: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    version: int | None = None


class TestOut(BaseModel):
    action: str
    reply_text: str | None
    intent: str | None
    handoff_reason: str | None
    version: int
    sources: list[str]
    input_tokens: int
    output_tokens: int
