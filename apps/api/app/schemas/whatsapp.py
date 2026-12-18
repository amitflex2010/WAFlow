import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

E164 = Annotated[str, StringConstraints(pattern=r"^\+[1-9]\d{6,14}$")]


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    waba_id: str
    phone_number_id: str
    display_phone_number: str
    business_name: str
    connection_status: str
    quality_status: str | None


class Template(BaseModel):
    name: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,512}$")]
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(_[A-Z]{2})?$")]
    parameters: list[Annotated[str, StringConstraints(min_length=1, max_length=1024)]] = Field([], max_length=20)


class MessageIn(BaseModel):
    account_id: uuid.UUID
    to: E164
    type: Literal["text", "template"]
    text: Annotated[str, StringConstraints(min_length=1, max_length=4096)] | None = None
    template: Template | None = None

    @model_validator(mode="after")
    def content_matches_type(self):
        if (self.type == "text" and self.text is None) or (self.type == "template" and self.template is None):
            raise ValueError(f"A {self.type} message needs `{self.type}`.")
        return self


class MessageQueued(BaseModel):
    message_id: uuid.UUID
    status: str
