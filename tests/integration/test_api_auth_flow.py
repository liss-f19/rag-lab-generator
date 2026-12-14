"""Sign-in and role-based access on the production stack (NFR-05)."""

from __future__ import annotations

import pytest

from rag_lab_generator.domain.models import UserRole
from tests.integration.conftest import API, Stack

pytestmark = pytest.mark.integration

PASSWORD = "correct-horse-battery"


def test_password_login_issues_a_working_token(stack: Stack) -> None:
    user, _ = stack.add_user(
        UserRole.INSTRUCTOR, email="anna.kowalska@pw.edu.pl", password=PASSWORD
    )

    # The e-mail is matched case-insensitively and without surrounding spaces.
    response = stack.client.post(
        f"{API}/auth/login",
        json={"email": "  Anna.Kowalska@PW.edu.pl ", "password": PASSWORD},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["user_id"] == str(user.user_id)
    me = stack.client.get(
        f"{API}/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["role"] == "instructor"


def test_failed_logins_do_not_reveal_which_e_mails_exist(stack: Stack) -> None:
    stack.add_user(UserRole.STUDENT, email="student@pw.edu.pl", password=PASSWORD)

    wrong_password = stack.client.post(
        f"{API}/auth/login",
        json={"email": "student@pw.edu.pl", "password": "not-the-password"},
    )
    unknown_email = stack.client.post(
        f"{API}/auth/login",
        json={"email": "nobody@pw.edu.pl", "password": PASSWORD},
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    first, second = wrong_password.json()["error"], unknown_email.json()["error"]
    assert first["code"] == second["code"] == "UNAUTHORIZED"
    assert first["message"] == second["message"]


def test_users_without_a_password_cannot_sign_in(stack: Stack) -> None:
    # Accounts created for scripts have a token but no password hash.
    stack.add_user(UserRole.RESEARCHER, email="script@pw.edu.pl")

    response = stack.client.post(
        f"{API}/auth/login", json={"email": "script@pw.edu.pl", "password": PASSWORD}
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer not-a-token"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
    ],
    ids=["missing", "malformed", "wrong-scheme"],
)
def test_requests_without_a_valid_token_are_rejected(
    stack: Stack, headers: dict[str, str]
) -> None:
    response = stack.client.get(f"{API}/documents", headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    assert response.json()["error"]["request_id"]


def test_each_role_reaches_only_its_endpoints(stack: Stack) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    _, student = stack.add_user(UserRole.STUDENT)
    _, researcher = stack.add_user(UserRole.RESEARCHER)
    stack.upload(instructor, "L5_Tutorial_FIFO_Pipe.md")
    retrieval = {"query": "mkfifo"}

    # Only instructors and administrators maintain course materials.
    for headers in (student, researcher):
        response = stack.client.post(
            f"{API}/documents",
            headers=headers,
            files={"file": ("notes.md", b"# Notes\n\nText.")},
            data={"metadata": '{"course_id": "sop2", "knowledge_base": "primary"}'},
        )
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "FORBIDDEN"
        assert stack.client.get(f"{API}/documents", headers=headers).status_code == 403

    # Researchers may preview retrieval; students may not.
    url = f"{API}/courses/sop2/retrieval"
    assert stack.client.post(url, headers=researcher, json=retrieval).status_code == 202
    assert stack.client.post(url, headers=student, json=retrieval).status_code == 403

    # Every signed-in role sees the course list.
    for headers in (instructor, student, researcher):
        courses = stack.client.get(f"{API}/courses", headers=headers)
        assert courses.status_code == 200
        assert [course["course_id"] for course in courses.json()] == ["sop2"]


def test_jobs_are_visible_only_to_their_owner_and_administrators(stack: Stack) -> None:
    _, instructor = stack.add_user(UserRole.INSTRUCTOR)
    _, other_instructor = stack.add_user(UserRole.INSTRUCTOR)
    _, administrator = stack.add_user(UserRole.ADMINISTRATOR)
    accepted = stack.upload(instructor, "L5_Tutorial_FIFO_Pipe.md")
    stack.run_worker()
    job_url, logs_url = accepted["status_url"], f"{accepted['status_url']}/logs"

    for url in (job_url, logs_url):
        assert stack.client.get(url, headers=instructor).status_code == 200
        assert stack.client.get(url, headers=administrator).status_code == 200
        # Another user gets the same answer as for a job that does not exist.
        hidden = stack.client.get(url, headers=other_instructor)
        assert hidden.status_code == 404
        assert hidden.json()["error"]["code"] == "NOT_FOUND"
