"""Assignment use cases on the API side: request, read, list, export."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from rag_lab_generator.application.jobs import JobService
from rag_lab_generator.domain.assignments import (
    Assignment,
    AssignmentConfiguration,
    AssignmentMode,
    AssignmentStatus,
    AssignmentSummary,
)
from rag_lab_generator.domain.errors import ConflictError, NotFoundError
from rag_lab_generator.domain.models import DocumentFilter, Job, JobType, User, UserRole
from rag_lab_generator.domain.ports import AssignmentRepository, DocumentRepository
from rag_lab_generator.generation.export import to_markdown

_SEE_ALL = frozenset({UserRole.INSTRUCTOR, UserRole.ADMINISTRATOR})


class AssignmentService:
    def __init__(
        self,
        *,
        assignments: AssignmentRepository,
        documents: DocumentRepository,
        jobs: JobService,
    ) -> None:
        self._assignments = assignments
        self._documents = documents
        self._jobs = jobs

    def request_generation(
        self,
        configuration: AssignmentConfiguration,
        user: User,
        request_id: str | None = None,
    ) -> Job:
        """Queue a generation; students get practice assignments (Stage 2, 3.2)."""
        _, total = self._documents.list_documents(
            DocumentFilter(course_id=configuration.course_id), limit=1, offset=0
        )
        if total == 0:
            raise NotFoundError(
                f"Course {configuration.course_id} has no documents.",
                details={"course_id": configuration.course_id},
            )
        mode = (
            AssignmentMode.PRACTICE
            if user.role is UserRole.STUDENT
            else AssignmentMode.OFFICIAL
        )
        parameters: dict[str, Any] = {
            "configuration": configuration.to_dict(),
            "mode": str(mode),
        }
        return self._jobs.submit(
            JobType.ASSIGNMENT_GENERATION,
            user,
            course_id=configuration.course_id,
            parameters=parameters,
            request_id=request_id,
        )

    def get(self, assignment_id: UUID, user: User) -> Assignment:
        assignment = self._assignments.get_assignment(assignment_id)
        if user.role not in _SEE_ALL and assignment.owner_id != user.user_id:
            # Same answer as for a missing assignment, so ids are not revealed.
            raise NotFoundError(
                "Assignment not found.", details={"assignment_id": str(assignment_id)}
            )
        return assignment

    def list(
        self, user: User, limit: int, offset: int
    ) -> tuple[list[AssignmentSummary], int]:
        owner = None if user.role in _SEE_ALL else user.user_id
        return self._assignments.list_assignments(owner, limit, offset)

    def export_markdown(
        self, assignment_id: UUID, user: User
    ) -> tuple[Assignment, str]:
        assignment = self.get(assignment_id, user)
        if assignment.status is not AssignmentStatus.COMPLETE:
            raise ConflictError(
                "Only a complete assignment can be exported; this one did not pass "
                "validation.",
                details={"assignment_id": str(assignment_id)},
            )
        return assignment, to_markdown(assignment)
