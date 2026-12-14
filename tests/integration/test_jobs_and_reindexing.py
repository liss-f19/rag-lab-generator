"""Job states, failures, queue outages and re-indexing (NFR-09, NFR-10, NFR-14)."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from rag_lab_generator.api.app import create_app
from rag_lab_generator.config import get_settings
from rag_lab_generator.container import build_container
from rag_lab_generator.domain.models import UserRole, vector_collection_name
from rag_lab_generator.infrastructure.chroma_index import ChromaVectorIndex
from rag_lab_generator.infrastructure.queue import RQJobQueue
from tests.conftest import set_environment_variables
from tests.integration.conftest import API, Stack, reset_process_caches
from tests.integration.helpers import (
    SOURCES,
    chunk_ids,
    cited_labels,
    index_sources,
    job_rows,
    stored_chunk_count,
)

pytestmark = pytest.mark.integration


def _events(stack: Stack, headers: dict[str, str], accepted: dict) -> list[str]:
    logs = stack.client.get(f"{accepted['status_url']}/logs", headers=headers)
    assert logs.status_code == 200, logs.text
    return [entry["event_type"] for entry in logs.json()]


def test_every_job_ends_in_a_recorded_state(stack: Stack) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    good = stack.upload(instructor, "L5_Tutorial_FIFO_Pipe.md")
    # Accepted at upload (it is not empty), but there is no text to index.
    blank = stack.upload(instructor, "blank.md", b"   \n\n \t \n")

    stack.run_worker()

    succeeded = stack.job(instructor, good)
    assert succeeded["status"] == "succeeded"
    assert succeeded["started_at"] and succeeded["completed_at"]
    assert _events(stack, instructor, good) == [
        "job.queued",
        "job.started",
        "job.succeeded",
    ]

    failed = stack.job(instructor, blank)
    assert failed["status"] == "failed"
    assert failed["error"]["code"] == "EMPTY_DOCUMENT"
    assert _events(stack, instructor, blank) == [
        "job.queued",
        "job.started",
        "job.failed",
    ]
    document = stack.client.get(
        f"{API}/documents/{blank['document_id']}", headers=instructor
    ).json()
    assert document["ingestion_status"] == "failed"
    assert stored_chunk_count(stack.container, UUID(blank["document_id"])) == 0


def test_a_job_delivered_twice_is_executed_once(stack: Stack) -> None:
    """RQ may deliver a job again; the second run must not re-ingest the document."""
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    accepted = stack.upload(instructor, "L5_Tutorial_FIFO_Pipe.md")
    stack.run_worker()
    document_id = UUID(accepted["document_id"])
    first_chunks = chunk_ids(stack.container, document_id)
    first_job = stack.job(instructor, accepted)

    stack.container.queue.enqueue(UUID(accepted["job_id"]))
    stack.run_worker()

    assert chunk_ids(stack.container, document_id) == first_chunks
    second_job = stack.job(instructor, accepted)
    assert second_job["status"] == "succeeded"
    assert second_job["completed_at"] == first_job["completed_at"]
    assert _events(stack, instructor, accepted).count("job.started") == 1


def test_reindexing_replaces_fragments_and_flags_old_citations(
    stack: Stack, tmp_path: Path
) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    total = index_sources(stack, instructor)
    assignment = stack.generate(instructor)
    assert all(item["resolved"] for item in assignment["evidence"])

    response = stack.client.post(f"{API}/courses/sop2/index", headers=instructor)
    assert response.status_code == 202, response.text
    job = stack.finished_job(instructor, response.json())

    assert job["status"] == "succeeded", job
    assert job["result"]["documents"] == job["result"]["indexed"] == len(SOURCES)
    assert job["result"]["failed"] == []
    assert job["result"]["chunk_count"] == stored_chunk_count(stack.container) == total

    # The vector store holds exactly the new fragments, with no stale vectors.
    model = job["result"]["embedding_model"]
    chroma = ChromaVectorIndex(tmp_path / "chroma")
    assert chroma.count(vector_collection_name("sop2", model)) == total

    # The assignment keeps its stored excerpts, but its citations no longer
    # resolve to a current fragment (ON DELETE SET NULL in PostgreSQL).
    url = f"{API}/assignments/{assignment['assignment_id']}"
    reread = stack.client.get(url, headers=instructor).json()
    unresolved = {item["label"] for item in reread["evidence"] if not item["resolved"]}
    assert unresolved == cited_labels(assignment) != set()
    assert all(item["excerpt"] for item in reread["evidence"])

    # Retrieval returns only fragments that exist after the re-index.
    documents = {UUID(item["document_id"]) for item in reread["evidence"]}
    current = set().union(*(chunk_ids(stack.container, d) for d in documents))
    result = stack.retrieve(instructor, query="mutex lock", top_k=5)
    assert {UUID(item["chunk_id"]) for item in result["evidence"]} <= current


def test_switching_the_embedding_model_requires_a_reindex(
    stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    index_sources(stack, instructor)
    old_model = stack.retrieve(instructor, query="mutex")["embedding_model"]

    # The worker restarts with another embedding model.
    monkeypatch.setenv("HASHING_DIMENSIONS", "128")
    reset_process_caches()
    query = {"query": "mutex"}
    response = stack.client.post(
        f"{API}/courses/sop2/retrieval", headers=instructor, json=query
    )
    outdated = stack.finished_job(instructor, response.json())

    assert outdated["status"] == "failed"
    assert outdated["error"]["code"] == "INDEX_OUTDATED"
    assert "Re-index" in outdated["error"]["message"]

    response = stack.client.post(f"{API}/courses/sop2/index", headers=instructor)
    assert stack.finished_job(instructor, response.json())["status"] == "succeeded"
    new_model = stack.retrieve(instructor, **query)["embedding_model"]

    assert new_model != old_model == "hashing-bow-1024"
    assert new_model == "hashing-bow-128"


def test_an_unreachable_queue_degrades_health_and_rejects_jobs(
    migrated_database: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_environment_variables(
        monkeypatch,
        tmp_path,
        DATABASE_URL=migrated_database,
        QUEUE_BACKEND="rq",
        REDIS_URL="redis://127.0.0.1:1/0",  # nothing listens on port 1
    )
    reset_process_caches()
    container = build_container(get_settings())
    assert isinstance(container.queue, RQJobQueue)
    stack = Stack(container=container, client=TestClient(create_app(container)))
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)

    try:
        with stack.client:
            health = stack.client.get(f"{API}/health")
            upload = stack.client.post(
                f"{API}/documents",
                headers=instructor,
                files={"file": ("notes.md", b"# Notes\n\nSemaphores.")},
                data={"metadata": '{"course_id": "sop2", "knowledge_base": "primary"}'},
            )
    finally:
        container.engine.dispose()
        reset_process_caches()

    assert health.status_code == 503
    assert health.json()["status"] == "degraded"
    assert health.json()["checks"] == {"database": "ok", "queue": "unavailable"}
    assert upload.status_code == 503
    assert upload.json()["error"]["code"] == "QUEUE_UNAVAILABLE"
    # The job that could not be queued is recorded as failed, not left queued.
    [job] = job_rows(container)
    assert job["status"] == "failed"
    assert job["error_code"] == "QUEUE_UNAVAILABLE"
