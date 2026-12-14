"""Assignment generation through the worker, stored in PostgreSQL (FR-17 to FR-24).

Generation uses the deterministic template model, so these tests check the
pipeline around the model (retrieval, validation, storage, access, export),
not the quality of the text.
"""

from __future__ import annotations

import pytest

from rag_lab_generator.domain.models import UserRole
from tests.integration.conftest import API, Stack
from tests.integration.helpers import SOURCES, cited_labels, index_sources

pytestmark = pytest.mark.integration


def test_an_instructor_generates_validates_and_exports_an_assignment(
    stack: Stack,
) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    index_sources(stack, instructor)

    assignment = stack.generate(
        instructor,
        topic="Synchronization with mutexes and condition variables",
        learning_outcomes=["Protect shared data with a mutex"],
        difficulty="intermediate",
        expected_duration_minutes=90,
    )

    assert assignment["mode"] == "official"
    assert assignment["status"] == "complete"
    assert assignment["validation_status"] == "passed"
    assert assignment["retrieval_architecture"] == "vector"
    assert assignment["configuration"]["expected_duration_minutes"] == 90
    assert not [i for i in assignment["issues"] if i["severity"] == "error"]
    assert any(section["key"] == "tasks" for section in assignment["sections"])
    generation = assignment["generation"]
    assert generation["generation_model"] == "fake-template"
    assert generation["embedding_model"].startswith("hashing-bow")
    assert {"prompt_version", "output_schema_version"} <= generation.keys()

    # Every citation points at stored primary evidence from the uploaded files.
    evidence = {item["label"]: item for item in assignment["evidence"]}
    cited = cited_labels(assignment)
    assert cited and cited <= evidence.keys()
    for label in cited:
        assert evidence[label]["knowledge_base"] == "primary"
        assert evidence[label]["filename"] in SOURCES
        assert evidence[label]["resolved"] is True
        assert evidence[label]["excerpt"]

    export = stack.client.get(
        f"{API}/assignments/{assignment['assignment_id']}/export",
        headers=instructor,
        params={"format": "markdown"},
    )
    assert export.status_code == 200, export.text
    assert export.headers["content-type"].startswith("text/markdown")
    assert export.headers["content-disposition"].startswith("attachment;")
    assert export.text.startswith(f"# {assignment['title']}")
    assert "## Sources" in export.text
    for label in cited:
        assert f"[{label}]" in export.text


def test_students_get_private_practice_assignments(stack: Stack) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    _, student = stack.add_user(UserRole.STUDENT)
    _, other_student = stack.add_user(UserRole.STUDENT)
    index_sources(stack, instructor)

    official = stack.generate(instructor)
    practice = stack.generate(student, topic="Named pipes and FIFO files")

    assert official["mode"] == "official"
    assert practice["mode"] == "practice"

    def listed(headers: dict[str, str]) -> set[str]:
        page = stack.client.get(f"{API}/assignments", headers=headers).json()
        assert page["total"] == len(page["items"])
        return {item["assignment_id"] for item in page["items"]}

    # Students see only their own assignments; instructors see all of them.
    assert listed(student) == {practice["assignment_id"]}
    assert listed(other_student) == set()
    assert listed(instructor) == {
        official["assignment_id"],
        practice["assignment_id"],
    }
    for headers, assignment in (
        (student, official),
        (other_student, practice),
    ):
        url = f"{API}/assignments/{assignment['assignment_id']}"
        assert stack.client.get(url, headers=headers).status_code == 404
        assert stack.client.get(f"{url}/export", headers=headers).status_code == 404


def test_generation_abstains_without_primary_evidence(stack: Stack) -> None:
    """A course with supplementary material only yields a blocked assignment (FR-21)."""
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    accepted = stack.upload(
        instructor,
        "L5_Tutorial_FIFO_Pipe.md",
        course_id="sop2-extra",
        knowledge_base="supplementary",
    )
    assert stack.finished_job(instructor, accepted)["status"] == "succeeded"

    assignment = stack.generate(
        instructor, course_id="sop2-extra", topic="Named pipes and FIFO files"
    )

    assert assignment["status"] == "incomplete"
    assert assignment["validation_status"] == "blocked"
    assert assignment["sections"] == []
    assert [issue["code"] for issue in assignment["issues"]] == ["NO_PRIMARY_EVIDENCE"]
    export = stack.client.get(
        f"{API}/assignments/{assignment['assignment_id']}/export", headers=instructor
    )
    assert export.status_code == 409
    assert export.json()["error"]["code"] == "CONFLICT"


def test_generation_for_a_course_without_documents_is_rejected(stack: Stack) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)

    response = stack.client.post(
        f"{API}/assignments/generate",
        headers=instructor,
        json={"course_id": "no-such-course", "topic": "Threads"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    # Nothing was queued for the worker.
    assert stack.client.get(f"{API}/assignments", headers=instructor).json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }
