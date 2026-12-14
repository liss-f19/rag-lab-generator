"""Integration fixtures: a dedicated PostgreSQL database and Redis.

TEST_DATABASE_URL must point to a throw-away database: the tests drop and
recreate the schema. TEST_REDIS_URL is optional; without it an in-process fake
Redis is used, which still exercises RQ end to end.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import fakeredis
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from redis import Redis

from rag_lab_generator import worker
from rag_lab_generator.api.app import create_app
from rag_lab_generator.application.auth import hash_password
from rag_lab_generator.cli import MIGRATIONS_DIR
from rag_lab_generator.config import get_settings
from rag_lab_generator.container import Container, build_container
from rag_lab_generator.domain.models import User, UserRole
from tests.conftest import set_environment_variables

DATASET = Path(__file__).resolve().parents[2] / "dataset"
API = "/api/v1"


@pytest.fixture(name="postgres_url", scope="session")
def postgres_url_fixture() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("TEST_DATABASE_URL does not point to PostgreSQL")
    return url


def alembic_config(url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", url)
    return config


@pytest.fixture(name="migrated_database")
def migrated_database_fixture(postgres_url: str) -> str:
    config = alembic_config(postgres_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    return postgres_url


@pytest.fixture(name="redis_connection")
def redis_connection_fixture() -> Iterator[Redis]:
    url = os.environ.get("TEST_REDIS_URL")
    connection = Redis.from_url(url) if url else fakeredis.FakeRedis()
    connection.flushdb()
    yield connection
    connection.flushdb()


def reset_process_caches() -> None:
    """Settings and the worker's runner are cached per process; tests change both."""
    get_settings.cache_clear()
    worker._runner.cache_clear()  # pylint: disable=protected-access


@pytest.fixture(name="container")
def container_fixture(
    migrated_database: str,
    redis_connection: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Container]:
    """API container and worker configured from the same environment.

    Embeddings use the offline hashing model and generation the deterministic
    template model, so the whole pipeline runs without a model server.
    """
    set_environment_variables(
        monkeypatch,
        tmp_path,
        DATABASE_URL=migrated_database,
        QUEUE_BACKEND="rq",
        QUEUE_NAME="rag-lab-test",
        LLM_PROVIDER="fake",
    )
    monkeypatch.setattr("redis.Redis.from_url", lambda url: redis_connection)
    reset_process_caches()
    container = build_container(get_settings())
    yield container
    container.engine.dispose()
    reset_process_caches()


@dataclass
class Stack:
    """The API under a test client, plus helpers that drive it like a user would."""

    container: Container
    client: TestClient

    def add_user(
        self, role: UserRole, *, email: str | None = None, password: str | None = None
    ) -> tuple[User, dict[str, str]]:
        user = User(
            user_id=uuid4(),
            email=email or f"{role}-{uuid4().hex[:8]}@pw.edu.pl",
            display_name=str(role).title(),
            role=role,
        )
        password_hash = hash_password(password) if password else None
        self.container.users.add_user(user, password_hash)
        token = self.container.tokens.issue(user.user_id)
        return user, {"Authorization": f"Bearer {token}"}

    def upload(
        self,
        headers: dict[str, str],
        filename: str,
        data: bytes | None = None,
        *,
        course_id: str = "sop2",
        knowledge_base: str = "primary",
        **metadata: Any,
    ) -> dict[str, Any]:
        """Upload a file from dataset/ (or the given bytes); returns the 202 body."""
        content = (DATASET / filename).read_bytes() if data is None else data
        fields = {"course_id": course_id, "knowledge_base": knowledge_base, **metadata}
        response = self.client.post(
            f"{API}/documents",
            headers=headers,
            files={"file": (filename, content)},
            data={"metadata": json.dumps(fields)},
        )
        assert response.status_code == 202, response.text
        return dict(response.json())

    def run_worker(self) -> None:
        """Drain the queue with the real RQ worker, then return."""
        worker.main(burst=True)

    def job(self, headers: dict[str, str], accepted: dict[str, Any]) -> dict[str, Any]:
        response = self.client.get(accepted["status_url"], headers=headers)
        assert response.status_code == 200, response.text
        return dict(response.json())

    def finished_job(
        self, headers: dict[str, str], accepted: dict[str, Any]
    ) -> dict[str, Any]:
        """Run the worker and return the job's final state."""
        self.run_worker()
        return self.job(headers, accepted)

    def retrieve(
        self, headers: dict[str, str], course_id: str = "sop2", **body: Any
    ) -> dict[str, Any]:
        """Submit a retrieval job, run it, and return its succeeded result."""
        response = self.client.post(
            f"{API}/courses/{course_id}/retrieval", headers=headers, json=body
        )
        assert response.status_code == 202, response.text
        job = self.finished_job(headers, response.json())
        assert job["status"] == "succeeded", job
        return dict(job["result"])

    def generate(self, headers: dict[str, str], **body: Any) -> dict[str, Any]:
        """Generate an assignment through the worker; returns the stored assignment."""
        request = {"course_id": "sop2", "topic": "Synchronization with mutexes"}
        response = self.client.post(
            f"{API}/assignments/generate", headers=headers, json=request | body
        )
        assert response.status_code == 202, response.text
        job = self.finished_job(headers, response.json())
        assert job["status"] == "succeeded", job
        assignment_id = job["result"]["assignment_id"]
        response = self.client.get(
            f"{API}/assignments/{assignment_id}", headers=headers
        )
        assert response.status_code == 200, response.text
        return dict(response.json())


@pytest.fixture(name="stack")
def stack_fixture(container: Container) -> Iterator[Stack]:
    with TestClient(create_app(container)) as client:
        yield Stack(container=container, client=client)
