"""What the application knows about a language model. Provider details stay in the adapters."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Completion:
    data: dict
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class Embedded:
    vectors: list[list[float]]
    model: str
    input_tokens: int
    latency_ms: int


class LLMError(Exception):
    """A code and token counts only: the provider's own text may quote the customer or the key."""

    def __init__(
        self,
        code: str,
        retryable: bool = False,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int = 0,
    ):
        super().__init__(code)
        self.metered = False  # a usage row was already written for it
        self.code, self.retryable = code, retryable
        self.input_tokens, self.output_tokens, self.latency_ms = input_tokens, output_tokens, latency_ms


class LLMProvider(Protocol):
    def generate_structured_output(
        self,
        messages: list[dict[str, str]],
        schema: dict,
        name: str,
        *,
        max_tokens: int,
        model: str,
        temperature: float | None,
    ) -> Completion: ...
