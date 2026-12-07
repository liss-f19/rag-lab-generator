"""Ollama adapters (with a mocked HTTP server) and password authentication."""

import json

import httpx
import pytest

from rag_lab_generator.application.auth import hash_password, verify_password
from rag_lab_generator.domain.errors import (
    EmbeddingError,
    GenerationError,
    InvalidRequestError,
)
from rag_lab_generator.infrastructure.ollama import (
    OllamaEmbeddingClient,
    OllamaLanguageModel,
)


def _embedder(handler) -> OllamaEmbeddingClient:  # type: ignore[no-untyped-def]
    return OllamaEmbeddingClient(
        base_url="http://ollama.test",
        model="bge-m3",
        timeout_seconds=5,
        batch_size=2,
        transport=httpx.MockTransport(handler),
    )


def _model(handler) -> OllamaLanguageModel:  # type: ignore[no-untyped-def]
    return OllamaLanguageModel(
        base_url="http://ollama.test",
        model="qwen2.5:7b",
        timeout_seconds=5,
        num_ctx=12288,
        temperature=0.2,
        max_output_tokens=1024,
        transport=httpx.MockTransport(handler),
    )


def test_embeddings_are_batched_and_counted() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        assert request.url.path == "/api/embed"
        vectors = [[float(len(text)), 1.0] for text in body["input"]]
        return httpx.Response(200, json={"embeddings": vectors, "prompt_eval_count": 3})

    batch = _embedder(handler).embed(["a", "bb", "ccc"])
    assert [call["input"] for call in calls] == [["a", "bb"], ["ccc"]]
    assert calls[0]["model"] == "bge-m3" and calls[0]["truncate"] is True
    assert batch.vectors == [[1.0, 1.0], [2.0, 1.0], [3.0, 1.0]]
    assert batch.token_count == 6
    assert _embedder(handler).model_id == "ollama-bge-m3"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, json={"error": "boom"}),
        httpx.Response(200, json={"embeddings": []}),
        httpx.Response(200, text="not json"),
    ],
)
def test_embedding_failures_become_domain_errors(response: httpx.Response) -> None:
    with pytest.raises(EmbeddingError):
        _embedder(lambda request: response).embed(["a"])


def test_chat_sends_schema_and_context_size_and_parses_json() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": '{"title": "Lab"}'},
                "prompt_eval_count": 1200,
                "eval_count": 300,
                "total_duration": 2_500_000_000,
            },
        )

    result = _model(handler).generate_json("system", "user", {"type": "object"})
    assert result.data == {"title": "Lab"}
    assert (result.prompt_tokens, result.completion_tokens, result.duration_ms) == (
        1200,
        300,
        2500.0,
    )
    assert seen["format"] == {"type": "object"}
    assert seen["stream"] is False
    assert seen["options"]["num_ctx"] == 12288
    assert [message["role"] for message in seen["messages"]] == ["system", "user"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={"error": "model not found"}),
        httpx.Response(200, json={"message": {"content": "this is not json"}}),
        httpx.Response(200, json={"message": {"content": "[1, 2]"}}),
    ],
)
def test_chat_failures_become_generation_errors(response: httpx.Response) -> None:
    with pytest.raises(GenerationError):
        _model(lambda request: response).generate_json("s", "u", {})


def test_ping_lists_local_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200, json={"models": [{"name": "qwen2.5:7b"}, {"name": "bge-m3"}]}
        )

    assert _model(handler).ping() == ["qwen2.5:7b", "bge-m3"]


def test_password_hashing_round_trip() -> None:
    stored = hash_password("correct horse battery")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("wrong password", stored)
    assert hash_password("correct horse battery") != stored  # random salt
    for broken in (None, "", "bcrypt$x", "scrypt$1$2$3$!!$??", "plain"):
        assert not verify_password("anything", broken)
    with pytest.raises(InvalidRequestError):
        hash_password("short")
