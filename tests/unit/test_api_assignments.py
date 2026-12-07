"""HTTP contract of login, courses, assignments, and the served web client."""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from rag_lab_generator.api.app import create_app
from rag_lab_generator.application.auth import hash_password
from rag_lab_generator.domain.models import User, UserRole
from tests.conftest import AppEnvironment, build_environment

API = "/api/v1"
MUTEX = (
    b"# Synchronization\n## Mutex\nA mutex protects a critical section so that only one "
    b"thread enters it. Call pthread_mutex_lock and pthread_mutex_unlock.\n"
)
REQUEST = {
    "course_id": "operating-systems",
    "topic": "mutex critical section",
    "learning_outcomes": ["Protect shared data with a mutex"],
    "difficulty": "intermediate",
    "expected_duration_minutes": 90,
}


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _upload(client: TestClient, headers: dict[str, str], base: str = "primary") -> None:
    response = client.post(
        f"{API}/documents",
        headers=headers,
        files={"file": ("sync.md", MUTEX)},
        data={
            "metadata": f'{{"course_id": "operating-systems", "knowledge_base": "{base}"}}'
        },
    )
    assert response.status_code == 202, response.text


def _generate(client: TestClient, headers: dict[str, str], **overrides: object) -> dict:
    accepted = client.post(
        f"{API}/assignments/generate", headers=headers, json={**REQUEST, **overrides}
    )
    assert accepted.status_code == 202, accepted.text
    job = client.get(accepted.json()["status_url"], headers=headers).json()
    assert job["status"] == "succeeded", job
    assert job["job_type"] == "assignment_generation"
    return job["result"]


def test_login_with_password(client: TestClient, env: AppEnvironment) -> None:
    user = User(uuid4(), "anna@pw.edu.pl", "Anna", UserRole.INSTRUCTOR)
    env.container.users.add_user(user, hash_password("long-enough-secret"))

    response = client.post(
        f"{API}/auth/login",
        json={"email": " Anna@PW.edu.pl ", "password": "long-enough-secret"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer" and body["user"]["role"] == "instructor"
    me = client.get(f"{API}/auth/me", headers=_headers(body["access_token"])).json()
    assert me["email"] == "anna@pw.edu.pl"

    for email, password in (
        ("anna@pw.edu.pl", "wrong-password"),
        ("nobody@pw.edu.pl", "x" * 10),
    ):
        failed = client.post(
            f"{API}/auth/login", json={"email": email, "password": password}
        )
        assert failed.status_code == 401
        assert (
            failed.json()["error"]["message"]
            == "The e-mail or password is not correct."
        )


def test_users_without_password_cannot_log_in(
    client: TestClient, env: AppEnvironment
) -> None:
    user, _ = env.add_user(UserRole.STUDENT)
    response = client.post(
        f"{API}/auth/login", json={"email": user.email, "password": "anything-long"}
    )
    assert response.status_code == 401


def test_generate_view_list_and_export(
    client: TestClient, instructor_headers: dict[str, str]
) -> None:
    _upload(client, instructor_headers)
    courses = client.get(f"{API}/courses", headers=instructor_headers).json()
    assert courses == [
        {
            "course_id": "operating-systems",
            "name": "operating-systems",
            "documents": 1,
            "indexed": 1,
        }
    ]

    result = _generate(
        client,
        instructor_headers,
        topic="  mutex critical section ",
        learning_outcomes=["Protect shared data with a mutex ", "  "],
    )
    assert result["status"] == "complete"
    assignment_id = result["assignment_id"]

    body = client.get(
        f"{API}/assignments/{assignment_id}", headers=instructor_headers
    ).json()
    assert body["status"] == "complete" and body["mode"] == "official"
    assert body["configuration"]["topic"] == "mutex critical section"
    assert body["configuration"]["learning_outcomes"] == [
        "Protect shared data with a mutex"
    ]
    assert (
        body["evidence"][0]["label"] == "E1" and body["evidence"][0]["resolved"] is True
    )
    assert {section["key"] for section in body["sections"]} >= {
        "title",
        "tasks",
        "assessment_rubric",
    }

    listing = client.get(f"{API}/assignments", headers=instructor_headers).json()
    assert (
        listing["total"] == 1 and listing["items"][0]["assignment_id"] == assignment_id
    )

    export = client.get(
        f"{API}/assignments/{assignment_id}/export?format=markdown",
        headers=instructor_headers,
    )
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/markdown")
    assert "attachment" in export.headers["content-disposition"]
    assert export.text.startswith("# ") and "## Sources" in export.text
    bad_format = client.get(
        f"{API}/assignments/{assignment_id}/export?format=pdf",
        headers=instructor_headers,
    )
    assert bad_format.status_code == 422


def test_students_get_private_practice_assignments(
    client: TestClient, env: AppEnvironment, instructor_headers: dict[str, str]
) -> None:
    _upload(client, instructor_headers)
    _, student_token = env.add_user(UserRole.STUDENT)
    _, other_token = env.add_user(UserRole.STUDENT)
    result = _generate(client, _headers(student_token))
    url = f"{API}/assignments/{result['assignment_id']}"

    assert client.get(url, headers=_headers(student_token)).json()["mode"] == "practice"
    assert client.get(url, headers=_headers(other_token)).status_code == 404
    assert client.get(url, headers=instructor_headers).status_code == 200
    assert (
        client.get(f"{API}/assignments", headers=_headers(other_token)).json()["total"]
        == 0
    )
    assert (
        client.get(f"{API}/assignments", headers=instructor_headers).json()["total"]
        == 1
    )


def test_incomplete_assignments_cannot_be_exported(
    client: TestClient, instructor_headers: dict[str, str]
) -> None:
    _upload(client, instructor_headers, base="supplementary")
    result = _generate(client, instructor_headers)
    assert result["status"] == "incomplete"
    export = client.get(
        f"{API}/assignments/{result['assignment_id']}/export",
        headers=instructor_headers,
    )
    assert export.status_code == 409
    assert export.json()["error"]["code"] == "CONFLICT"
    body = client.get(
        f"{API}/assignments/{result['assignment_id']}", headers=instructor_headers
    ).json()
    assert body["issues"][0]["code"] == "NO_PRIMARY_EVIDENCE"


def test_generation_requests_are_validated(
    client: TestClient, instructor_headers: dict[str, str]
) -> None:
    unknown = client.post(
        f"{API}/assignments/generate", headers=instructor_headers, json=REQUEST
    )
    assert unknown.status_code == 404
    for patch in (
        {"topic": "x"},
        {"topic": "   ab   "},
        {"difficulty": "extreme"},
        {"expected_duration_minutes": 5},
        {"extra": 1},
    ):
        response = client.post(
            f"{API}/assignments/generate",
            headers=instructor_headers,
            json={**REQUEST, **patch},
        )
        assert response.status_code == 422, patch
    assert (
        client.get(
            f"{API}/assignments/{uuid4()}", headers=instructor_headers
        ).status_code
        == 404
    )


def test_health_reports_models(client: TestClient) -> None:
    models = client.get(f"{API}/health").json()["models"]
    assert models == {"embedding": "hashing:bge-m3", "generation": "fake:qwen2.5:7b"}


def test_built_web_client_is_served(tmp_path: Path) -> None:
    env = build_environment(tmp_path)
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(
        "<!doctype html><title>RAG Lab Generator</title>", encoding="utf-8"
    )
    env.container.settings = env.container.settings.model_copy(
        update={"web_dist_dir": dist}
    )
    with TestClient(create_app(env.container)) as client:
        page = client.get("/")
        assert page.status_code == 200 and "RAG Lab Generator" in page.text
        assert client.get(f"{API}/health").status_code == 200
