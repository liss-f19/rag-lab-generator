"""Assignment generation, inspection and export (FR-10, FR-17 to FR-24)."""

from __future__ import annotations

import re
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import Response

from rag_lab_generator.api.assignment_schemas import (
    AssignmentGenerateIn,
    AssignmentOut,
    AssignmentPage,
    AssignmentSummaryOut,
)
from rag_lab_generator.api.deps import ContainerDep, CurrentUser, GenerationUser
from rag_lab_generator.api.errors import request_id_of
from rag_lab_generator.api.schemas import JobAccepted

router = APIRouter(prefix="/assignments", tags=["assignments"])


@router.post(
    "/generate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobAccepted,
    summary="Start generating an assignment from the course materials",
)
def generate(
    body: AssignmentGenerateIn,
    request: Request,
    container: ContainerDep,
    user: GenerationUser,
) -> JobAccepted:
    job = container.assignment_service.request_generation(
        body.to_domain(), user, request_id_of(request)
    )
    return JobAccepted.from_domain(job)


@router.get("", response_model=AssignmentPage, summary="Assignments you may see")
def list_assignments(
    container: ContainerDep,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AssignmentPage:
    items, total = container.assignment_service.list(user, limit, offset)
    return AssignmentPage(
        items=[AssignmentSummaryOut.from_domain(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{assignment_id}",
    response_model=AssignmentOut,
    summary="Sections, validation state and evidence of one assignment",
)
def get_assignment(
    assignment_id: UUID, container: ContainerDep, user: CurrentUser
) -> AssignmentOut:
    assignment = container.assignment_service.get(assignment_id, user)
    unresolved = container.assignments.unresolved_labels(assignment_id)
    return AssignmentOut.from_domain(assignment, unresolved)


@router.get(
    "/{assignment_id}/export",
    summary="Download a complete assignment with its sources",
    responses={200: {"content": {"text/markdown": {}}}},
)
def export_assignment(
    assignment_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
    export_format: Annotated[Literal["markdown"], Query(alias="format")] = "markdown",
) -> Response:
    del export_format  # only Markdown so far; PDF is planned (FR-24)
    assignment, text = container.assignment_service.export_markdown(assignment_id, user)
    slug = (
        re.sub(r"[^a-z0-9]+", "-", assignment.title.lower()).strip("-")[:60]
        or "assignment"
    )
    return Response(
        content=text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{slug}.md"'},
    )
