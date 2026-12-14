"""End-to-end on the production stack: PostgreSQL, RQ, the worker, and Chroma."""

from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from rag_lab_generator.config import get_settings
from rag_lab_generator.container import build_container
from rag_lab_generator.domain.models import DocumentFilter, UserRole
from rag_lab_generator.infrastructure.orm import Base
from tests.integration.conftest import API, Stack
from tests.integration.helpers import SOURCES, stored_chunk_count

pytestmark = pytest.mark.integration


def test_migrations_produce_the_mapped_schema(migrated_database: str) -> None:
    engine = create_engine(migrated_database)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)
    engine.dispose()
    assert not differences, differences


def test_upload_index_and_retrieve_through_the_worker(stack: Stack) -> None:
    _, headers = stack.add_user(UserRole.INSTRUCTOR)
    client = stack.client
    checks = client.get(f"{API}/health").json()["checks"]
    assert checks == {"database": "ok", "queue": "ok"}
    accepted = [stack.upload(headers, name) for name in SOURCES]
    assert all(item["ingestion_status"] == "queued" for item in accepted)

    stack.run_worker()

    total_chunks = 0
    for item in accepted:
        job = stack.job(headers, item)
        assert job["status"] == "succeeded", job
        total_chunks += job["result"]["chunk_count"]
        url = f"{API}/documents/{item['document_id']}"
        assert client.get(url, headers=headers).json()["ingestion_status"] == "indexed"
    assert stored_chunk_count(stack.container) == total_chunks > 10

    query = "How do I create a FIFO with mkfifo and open it for reading?"
    result = stack.retrieve(headers, query=query, top_k=3)

    assert len(result["evidence"]) == 3
    assert result["evidence"][0]["filename"] == "L5_Tutorial_FIFO_Pipe.md"
    assert result["evidence"][0]["section_path"]

    # Data survives a restart of the API process (NFR-08).
    restarted = build_container(get_settings())
    documents, total = restarted.document_service.list(
        DocumentFilter(course_id="sop2"), 10, 0
    )
    assert total == 3
    assert sum(document.chunk_count for document in documents) == total_chunks
    restarted.engine.dispose()
