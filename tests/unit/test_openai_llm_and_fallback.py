"""The OpenAI-compatible language model and the "auto" provider."""

import json
from pathlib import Path

import httpx
import openai
import pytest

from rag_lab_generator import container
from rag_lab_generator.api.routers.health import _model_label
from rag_lab_generator.container import build_embedder, build_language_model
from rag_lab_generator.domain.errors import GenerationError, IndexOutdatedError
from rag_lab_generator.domain.models import KnowledgeBaseRole, RetrievalQuery
from rag_lab_generator.domain.policy import EvidencePurpose, SourceAuthorityPolicy
from rag_lab_generator.infrastructure.embeddings import HashingEmbeddingClient
from rag_lab_generator.infrastructure.ollama import ollama_has_model
from rag_lab_generator.infrastructure.openai_llm import OpenAILanguageModel
from rag_lab_generator.retrieval.vector import VectorRetrievalStrategy
from tests.conftest import AppEnvironment, make_settings
from tests.fakes import InMemoryVectorIndex

API = {
    "embedding_provider": "auto",
    "llm_provider": "auto",
    "openai_base_url": "https://api.test/v1",
    "openai_api_key": "secret-key",
    "openai_embedding_model": "embed-x",
    "openai_llm_model": "chat-x",
}


def _model(handler) -> OpenAILanguageModel:  # type: ignore[no-untyped-def]
    model = OpenAILanguageModel(
        api_key="secret-key",
        model="chat-x",
        timeout_seconds=5,
        max_retries=0,
        temperature=0.2,
        max_output_tokens=1024,
        base_url="https://api.test/v1",
    )
    model._client = openai.OpenAI(  # pylint: disable=protected-access
        api_key="secret-key",
        base_url="https://api.test/v1",
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return model


def _answer(content: str, finish_reason: str = "stop") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "1",
            "object": "chat.completion",
            "created": 0,
            "model": "chat-x",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish_reason,
                    "message": {"role": "assistant", "content": content},
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
        },
    )


def test_chat_sends_the_schema_and_parses_json() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://api.test/v1/chat/completions"
        calls.append(json.loads(request.content))
        return _answer('{"title": "Lab"}')

    result = _model(handler).generate_json("system", "user", {"type": "object"})
    assert result.data == {"title": "Lab"}
    assert (result.prompt_tokens, result.completion_tokens) == (12, 3)
    assert calls[0]["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert len(calls) == 1


def test_rejected_options_are_dropped_and_code_fences_removed() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return httpx.Response(400, json={"error": {"message": "unsupported"}})
        return _answer('```json\n{"title": "Lab"}\n```')

    result = _model(handler).generate_json("system", "user", {"type": "object"})
    assert result.data == {"title": "Lab"}
    assert set(calls[1]) == {"model", "messages"}
    assert '{"type": "object"}' in calls[1]["messages"][0]["content"]


@pytest.mark.parametrize("content", ["not json", "[1, 2]", ""])
def test_unusable_answers_become_generation_errors(content: str) -> None:
    with pytest.raises(GenerationError):
        _model(lambda request: _answer(content)).generate_json("s", "u", {})


def test_reaching_the_output_limit_is_explained() -> None:
    with pytest.raises(GenerationError, match="OPENAI_LLM_MAX_OUTPUT_TOKENS"):
        _model(lambda request: _answer("", "length")).generate_json("s", "u", {})


def test_api_errors_show_the_status_but_not_the_response_body() -> None:
    response = httpx.Response(401, json={"error": {"message": "bad secret-key"}})
    with pytest.raises(GenerationError) as error:
        _model(lambda request: response).generate_json("s", "u", {})
    assert "HTTP 401" in error.value.message
    assert "secret-key" not in error.value.message


def test_ollama_model_check() -> None:
    def check(model: str, response: httpx.Response) -> bool:
        transport = httpx.MockTransport(lambda request: response)
        return ollama_has_model("http://ollama.test", model, transport=transport)

    models = {"models": [{"name": "bge-m3:latest"}, {"name": "qwen2.5:7b"}]}
    assert check("bge-m3", httpx.Response(200, json=models))
    assert check("qwen2.5:7b", httpx.Response(200, json=models))
    assert not check("qwen2.5:3b", httpx.Response(200, json=models))
    assert not check("bge-m3", httpx.Response(200, json={"models": []}))
    assert not check("bge-m3", httpx.Response(500))


@pytest.mark.parametrize(
    ("available", "overrides", "embedding", "llm"),
    [
        (True, {}, "ollama-bge-m3", "ollama-qwen2.5:7b"),
        (False, {}, "openai-embed-x", "openai-chat-x"),
        (False, {"openai_base_url": None}, "ollama-bge-m3", "ollama-qwen2.5:7b"),
        (False, {"openai_api_key": ""}, "ollama-bge-m3", "ollama-qwen2.5:7b"),
        (False, {"openai_embedding_model": ""}, "ollama-bge-m3", "openai-chat-x"),
    ],
)
def test_auto_provider(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    available: bool,
    overrides: dict[str, object],
    embedding: str,
    llm: str,
) -> None:
    monkeypatch.setattr(container, "ollama_has_model", lambda *_: available)
    settings = make_settings(tmp_path, **{**API, **overrides})
    assert build_embedder(settings).model_id == embedding
    assert build_language_model(settings).model_id == llm


def test_openai_language_model_needs_a_key(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="LLM_PROVIDER"):
        build_language_model(make_settings(tmp_path, llm_provider="openai"))


def test_health_model_labels() -> None:
    assert (
        _model_label("auto", "bge-m3", "embed-x") == "ollama:bge-m3 or openai:embed-x"
    )
    assert _model_label("auto", "bge-m3", None) == "ollama:bge-m3"
    assert _model_label("openai", "bge-m3", "embed-x") == "openai:embed-x"
    assert _model_label("hashing", "bge-m3", "embed-x") == "hashing:bge-m3"


def test_retrieval_asks_for_a_reindex_after_a_model_switch(env: AppEnvironment) -> None:
    document = env.add_document("os", KnowledgeBaseRole.PRIMARY)
    env.container.documents.set_ingestion_status(document.document_id, "indexed")
    strategy = VectorRetrievalStrategy(
        documents=env.container.documents,
        embedder=HashingEmbeddingClient(64),
        index=InMemoryVectorIndex(),
    )
    with pytest.raises(IndexOutdatedError, match="Re-index"):
        strategy.retrieve(
            RetrievalQuery(course_id="os", text="mutex"),
            SourceAuthorityPolicy.for_purpose(EvidencePurpose.MANDATORY),
            3,
        )
