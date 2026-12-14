"""Ollama adapters: local embeddings and local structured generation.

The native API is used instead of the OpenAI-compatible one because only the
native API accepts `num_ctx`: Ollama's default context of 4096 tokens is too
small for an assignment prompt and would silently truncate the evidence.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import httpx

from rag_lab_generator.domain.errors import EmbeddingError, GenerationError
from rag_lab_generator.domain.ports import EmbeddingBatch, LanguageModelResult


def ollama_has_model(
    base_url: str,
    model: str,
    timeout_seconds: float = 3.0,
    transport: httpx.BaseTransport | None = None,
) -> bool:
    """Whether Ollama answers and the model is pulled."""
    try:
        with httpx.Client(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        ) as client:
            response = client.get("/api/tags")
            response.raise_for_status()
            names = {item.get("name") for item in response.json().get("models") or []}
    except (httpx.HTTPError, ValueError):
        return False
    return (model if ":" in model else f"{model}:latest") in names


class OllamaEmbeddingClient:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float,
        batch_size: int = 16,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        self._model = model
        self._batch_size = batch_size

    @property
    def model_id(self) -> str:
        return f"ollama-{self._model}"

    def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), self._batch_size):
            batch = list(texts[start : start + self._batch_size])
            try:
                response = self._client.post(
                    "/api/embed",
                    json={"model": self._model, "input": batch, "truncate": True},
                )
                response.raise_for_status()
                body = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise EmbeddingError(
                    "The local embedding model (Ollama) did not answer. Is Ollama "
                    f"running, and is the model '{self._model}' pulled?",
                    details={"provider": "ollama", "error": type(exc).__name__},
                ) from exc
            embeddings = body.get("embeddings") or []
            if len(embeddings) != len(batch):
                raise EmbeddingError(
                    "Ollama returned a different number of embeddings than requested.",
                    details={"provider": "ollama"},
                )
            vectors.extend(embeddings)
            tokens += int(body.get("prompt_eval_count") or 0)
        return EmbeddingBatch(vectors=vectors, token_count=tokens)


class OllamaLanguageModel:
    def __init__(  # pylint: disable=too-many-arguments
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float,
        num_ctx: int,
        temperature: float,
        max_output_tokens: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        self._model = model
        self._options = {
            "num_ctx": num_ctx,
            "temperature": temperature,
            "num_predict": max_output_tokens,
            "seed": 42,
        }

    @property
    def model_id(self) -> str:
        return f"ollama-{self._model}"

    def generate_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> LanguageModelResult:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": schema,
            "stream": False,
            "options": self._options,
            "keep_alive": "30m",
        }
        try:
            response = self._client.post("/api/chat", json=payload)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPError as exc:
            raise GenerationError(
                "The local language model (Ollama) did not answer. Is Ollama running, "
                f"and is the model '{self._model}' pulled?",
                details={"provider": "ollama", "error": type(exc).__name__},
            ) from exc
        content = (body.get("message") or {}).get("content", "")
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise GenerationError(
                "The language model did not return valid JSON.",
                details={"provider": "ollama", "done_reason": body.get("done_reason")},
            ) from exc
        if not isinstance(data, dict):
            raise GenerationError(
                "The language model returned JSON that is not an object."
            )
        return LanguageModelResult(
            data=data,
            prompt_tokens=int(body.get("prompt_eval_count") or 0),
            completion_tokens=int(body.get("eval_count") or 0),
            duration_ms=round(int(body.get("total_duration") or 0) / 1_000_000, 1),
        )

    def ping(self) -> list[str]:
        """Return the names of the locally available models."""
        response = self._client.get("/api/tags")
        response.raise_for_status()
        return [model.get("name", "") for model in response.json().get("models", [])]
