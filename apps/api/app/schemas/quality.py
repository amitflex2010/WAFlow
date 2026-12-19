"""Unanswered questions, evaluation sets and their results."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Expected = Literal["answer", "clarify", "decline", "dont_know", "handoff"]
Verdict = Literal["supported", "unsupported", "no_claim"]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Unanswered(BaseModel):
    question: str
    times: int
    last_asked: datetime


class Dismiss(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Question


class CaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Question
    expected: Expected
    expected_document: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class CaseOut(CaseIn):
    model_config = ConfigDict(from_attributes=True, extra="ignore")
    id: uuid.UUID


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str
    model: str
    top_k: int
    created_at: datetime


class Excerpt(BaseModel):
    filename: str
    text: str


class ResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    question: str
    expected: str
    expected_document: str | None
    status: str
    reply: str | None
    action: str | None
    intent: str | None
    knowledge: str | None
    excerpts: list[Excerpt]
    verdict: str | None
    verdict_reason: str | None
    override: str | None
    error_code: str | None
    passed: bool | None = None


class Summary(BaseModel):
    """Several measures, on purpose not one score. A rate with nothing to measure is null."""

    cases: int
    done: int
    failed: int
    passed: int
    claim_answers: int
    unsupported: int
    unsupported_rate: float | None
    dont_know: int
    handoff_precision: float | None
    handoff_recall: float | None
    decline_accuracy: float | None
    retrieval_cases: int
    retrieval_hits: int
    input_tokens: int
    output_tokens: int
    average_latency_ms: int | None


class RunDetail(RunOut):
    summary: Summary
    results: list[ResultOut]


class Overrule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Verdict | None
