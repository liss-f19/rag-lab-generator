"""Shared data and database checks for the integration tests."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from rag_lab_generator.container import Container
from rag_lab_generator.infrastructure.orm import BackgroundJobRow, DocumentChunkRow
from tests.integration.conftest import Stack

# Three primary tutorials of the operating-systems course (sop2).
SOURCES = [
    "L4_Tutorial_Synchronization.md",
    "L5_Tutorial_FIFO_Pipe.md",
    "L6_Tutorial_Shared_Memory.md",
]


def index_sources(stack: Stack, headers: dict[str, str]) -> int:
    """Upload and index SOURCES as primary material; returns the fragment count."""
    accepted = [stack.upload(headers, name) for name in SOURCES]
    stack.run_worker()
    total = 0
    for item in accepted:
        job = stack.job(headers, item)
        assert job["status"] == "succeeded", job
        total += job["result"]["chunk_count"]
    return total


def cited_labels(assignment: dict[str, Any]) -> set[str]:
    """Evidence labels cited anywhere in an assignment's sections."""
    labels: set[str] = set()
    for section in assignment["sections"]:
        content = section["content"]
        for item in content.get("items", []) + content.get("requirements", []):
            labels.update(item.get("evidence", []))
    return labels


def stored_chunk_count(container: Container, document_id: UUID | None = None) -> int:
    count = func.count()  # pylint: disable=not-callable
    statement = select(count).select_from(DocumentChunkRow)
    if document_id is not None:
        statement = statement.where(DocumentChunkRow.document_id == document_id)
    with container.engine.connect() as connection:
        return int(connection.execute(statement).scalar() or 0)


def chunk_ids(container: Container, document_id: UUID) -> set[UUID]:
    statement = select(DocumentChunkRow.chunk_id).where(
        DocumentChunkRow.document_id == document_id
    )
    with container.engine.connect() as connection:
        return set(connection.execute(statement).scalars())


def job_rows(container: Container) -> list[dict[str, Any]]:
    """All background_jobs rows, read directly from the database."""
    statement = select(BackgroundJobRow.__table__)
    with container.engine.connect() as connection:
        return [dict(row) for row in connection.execute(statement).mappings()]
