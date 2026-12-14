"""Source-authority policy and metadata filters on PostgreSQL and Chroma (FR-11 to FR-13)."""

from __future__ import annotations

import pytest

from rag_lab_generator.domain.models import UserRole
from tests.integration.conftest import API, Stack

pytestmark = pytest.mark.integration

FIFO_QUERY = "How do I create a FIFO with mkfifo and open it for reading?"


def _index(stack: Stack, headers: dict[str, str], *uploads: tuple[str, str]) -> dict:
    """Upload (filename, knowledge base) pairs, index them; returns ids by filename."""
    accepted = {
        name: stack.upload(headers, name, knowledge_base=knowledge_base)
        for name, knowledge_base in uploads
    }
    stack.run_worker()
    for item in accepted.values():
        assert stack.job(headers, item)["status"] == "succeeded"
    return {name: item["document_id"] for name, item in accepted.items()}


def test_mandatory_evidence_comes_only_from_the_primary_base(stack: Stack) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    _index(
        stack,
        instructor,
        ("L4_Tutorial_Synchronization.md", "primary"),
        ("L6_Tutorial_Shared_Memory.md", "primary"),
        # The only document about FIFOs is supplementary.
        ("L5_Tutorial_FIFO_Pipe.md", "supplementary"),
    )

    context = stack.retrieve(instructor, query=FIFO_QUERY, top_k=5, purpose="context")
    mandatory = stack.retrieve(
        instructor, query=FIFO_QUERY, top_k=5, purpose="mandatory"
    )

    supplementary = [
        item
        for item in context["evidence"]
        if item["knowledge_base"] == "supplementary"
    ]
    assert supplementary, "context retrieval may use supplementary material"
    for item in supplementary:
        # Ranked below a primary fragment of the same similarity.
        assert item["score"] == pytest.approx(item["similarity"] - 0.05, abs=1e-5)
    assert mandatory["purpose"] == "mandatory"
    assert mandatory["evidence"]
    assert {item["knowledge_base"] for item in mandatory["evidence"]} == {"primary"}
    assert "L5_Tutorial_FIFO_Pipe.md" not in {
        item["filename"] for item in mandatory["evidence"]
    }


def test_metadata_changes_apply_to_retrieval_without_reindexing(stack: Stack) -> None:
    """Filters are resolved in PostgreSQL, so the vector store holds no stale copy."""
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    ids = _index(
        stack,
        instructor,
        ("L4_Tutorial_Synchronization.md", "primary"),
        ("L5_Tutorial_FIFO_Pipe.md", "primary"),
        ("L6_Tutorial_Shared_Memory.md", "primary"),
    )
    shared_memory = ids["L6_Tutorial_Shared_Memory.md"]

    before = stack.retrieve(instructor, query=FIFO_QUERY, top_k=5, topic="shm")
    assert before["evidence"] == []

    patched = stack.client.patch(
        f"{API}/documents/{shared_memory}/metadata",
        headers=instructor,
        json={"topic": "shm", "document_type": "tutorial"},
    )
    assert patched.status_code == 200, patched.text

    after = stack.retrieve(instructor, query=FIFO_QUERY, top_k=5, topic="shm")
    assert after["evidence"]
    assert {item["document_id"] for item in after["evidence"]} == {shared_memory}

    listed = stack.client.get(
        f"{API}/documents",
        headers=instructor,
        params={"course_id": "sop2", "document_type": "tutorial"},
    ).json()
    assert [item["document_id"] for item in listed["items"]] == [shared_memory]


def test_retrieval_is_scoped_to_one_course(stack: Stack) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    for course_id, name in (
        ("sop1", "L1_Tutorial_Filesystem.md"),
        ("sop2", "L5_Tutorial_FIFO_Pipe.md"),
    ):
        accepted = stack.upload(instructor, name, course_id=course_id)
        assert stack.finished_job(instructor, accepted)["status"] == "succeeded"

    result = stack.retrieve(instructor, course_id="sop1", query=FIFO_QUERY, top_k=10)

    assert result["evidence"]
    assert {item["filename"] for item in result["evidence"]} == {
        "L1_Tutorial_Filesystem.md"
    }
