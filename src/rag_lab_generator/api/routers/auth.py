"""Login with e-mail and password; returns a bearer token (NFR-05)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from rag_lab_generator.api.assignment_schemas import LoginIn, LoginOut, UserOut
from rag_lab_generator.api.deps import ContainerDep, CurrentUser

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=LoginOut,
    summary="Exchange e-mail and password for a token",
)
async def login(body: LoginIn, container: ContainerDep) -> LoginOut:
    # scrypt is deliberately slow: keep it off the event loop.
    user, token = await run_in_threadpool(
        container.auth_service.login, body.email, body.password
    )
    return LoginOut(access_token=token, user=UserOut.from_domain(user))


@router.get("/me", response_model=UserOut, summary="The signed-in user")
def me(user: CurrentUser) -> UserOut:
    return UserOut.from_domain(user)
