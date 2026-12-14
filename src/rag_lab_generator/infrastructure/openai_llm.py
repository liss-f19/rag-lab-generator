"""Structured generation through any OpenAI-compatible chat API."""

from __future__ import annotations

import json
import logging
import re
from time import perf_counter
from typing import Any

import openai

from rag_lab_generator.domain.errors import GenerationError
from rag_lab_generator.domain.ports import LanguageModelResult

logger = logging.getLogger(__name__)

_CODE_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*)\n\s*```\s*$", re.DOTALL)


def describe_api_error(exc: openai.OpenAIError) -> str:
    """A short cause without the response body, which may repeat the prompt."""
    if isinstance(exc, openai.APIStatusError):
        return f"{type(exc).__name__}, HTTP {exc.status_code}"
    return type(exc).__name__


class OpenAILanguageModel:
    """Chat completions that return a JSON object.

    Compatible servers differ in the options they accept. If one rejects the
    JSON schema or the sampling options with HTTP 400, the request is sent once
    more without them; the schema is always in the prompt, and the generation
    service validates the answer in both cases.
    """

    def __init__(  # pylint: disable=too-many-arguments
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
        temperature: float,
        max_output_tokens: int,
        base_url: str | None = None,
    ) -> None:
        self._client = openai.OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_seconds,
            max_retries=max_retries,
        )
        self._model = model
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens

    @property
    def model_id(self) -> str:
        return f"openai-{self._model}"

    def generate_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> LanguageModelResult:
        request: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {
                    "role": "system",
                    "content": f"{system}\n\nJSON schema of the answer:\n"
                    f"{json.dumps(schema)}",
                },
                {"role": "user", "content": user},
            ],
        }
        options: dict[str, Any] = {
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "assignment", "schema": schema},
            },
        }
        started = perf_counter()
        try:
            try:
                response = self._client.chat.completions.create(**request, **options)
            except openai.BadRequestError:
                logger.warning(
                    "The API rejected the JSON schema or sampling options; "
                    "retrying without them."
                )
                response = self._client.chat.completions.create(**request)
        except openai.OpenAIError as exc:
            raise GenerationError(
                f"The language model API request failed ({describe_api_error(exc)}).",
                details={"provider": "openai", "error": type(exc).__name__},
            ) from exc
        duration_ms = round((perf_counter() - started) * 1000, 1)
        if not response.choices:
            raise GenerationError("The language model API returned no answer.")
        choice = response.choices[0]
        content = choice.message.content or ""
        if choice.finish_reason == "length":
            raise GenerationError(
                "The language model reached its output limit before it finished. "
                "Increase OPENAI_LLM_MAX_OUTPUT_TOKENS.",
                details={"provider": "openai", "finish_reason": "length"},
            )
        fenced = _CODE_FENCE.match(content)
        try:
            data = json.loads(fenced.group(1) if fenced else content)
        except json.JSONDecodeError as exc:
            raise GenerationError(
                "The language model did not return valid JSON.",
                details={"provider": "openai", "finish_reason": choice.finish_reason},
            ) from exc
        if not isinstance(data, dict):
            raise GenerationError(
                "The language model returned JSON that is not an object."
            )
        usage = response.usage
        return LanguageModelResult(
            data=data,
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            duration_ms=duration_ms,
        )
