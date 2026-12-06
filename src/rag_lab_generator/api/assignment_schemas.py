"""Request and response models for login, courses and assignments."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from rag_lab_generator.api.schemas import COURSE_ID_PATTERN
from rag_lab_generator.domain.assignments import (
    Assignment,
    AssignmentConfiguration,
    AssignmentSummary,
)
from rag_lab_generator.domain.models import User


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    role: str

    @classmethod
    def from_domain(cls, user: User) -> UserOut:
        return cls(
            user_id=user.user_id,
            email=user.email,
            display_name=user.display_name,
            role=str(user.role),
        )


class LoginOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


class CourseOut(BaseModel):
    course_id: str
    name: str
    documents: int
    indexed: int


class AssignmentGenerateIn(BaseModel):
    """The pedagogical configuration of FR-10 (Stage 2, Section 8.2)."""

    # Whitespace is stripped before the length checks, also inside the lists.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    course_id: str = Field(pattern=COURSE_ID_PATTERN)
    topic: str = Field(min_length=3, max_length=300)
    learning_outcomes: list[str] = Field(default_factory=list, max_length=20)
    difficulty: Literal["introductory", "intermediate", "advanced"] = "intermediate"
    course_stage: str | None = Field(default=None, max_length=120)
    target_competencies: list[str] = Field(default_factory=list, max_length=20)
    expected_duration_minutes: int = Field(default=120, ge=30, le=480)
    assignment_format: Literal[
        "individual_lab", "team_project", "practice_exercise"
    ] = "individual_lab"

    def to_domain(self) -> AssignmentConfiguration:
        return AssignmentConfiguration(
            course_id=self.course_id,
            topic=self.topic,
            learning_outcomes=tuple(item for item in self.learning_outcomes if item),
            difficulty=self.difficulty,
            course_stage=self.course_stage or None,
            target_competencies=tuple(
                item for item in self.target_competencies if item
            ),
            expected_duration_minutes=self.expected_duration_minutes,
            assignment_format=self.assignment_format,
        )


class EvidenceOut(BaseModel):
    label: str
    chunk_id: UUID
    document_id: UUID
    filename: str
    knowledge_base: str
    section_path: list[str]
    page_number: int | None
    excerpt: str
    similarity: float
    resolved: bool


class IssueOut(BaseModel):
    code: str
    severity: str
    message: str
    section: str | None
    item: str | None


class SectionOut(BaseModel):
    key: str
    position: int
    content: dict[str, Any]


class AssignmentOut(BaseModel):
    assignment_id: UUID
    course_id: str
    owner_id: UUID
    mode: str
    status: str
    validation_status: str
    retrieval_architecture: str
    title: str
    configuration: dict[str, Any]
    sections: list[SectionOut]
    evidence: list[EvidenceOut]
    issues: list[IssueOut]
    generation: dict[str, Any]
    created_at: datetime | None

    @classmethod
    def from_domain(cls, assignment: Assignment, unresolved: set[str]) -> AssignmentOut:
        return cls(
            assignment_id=assignment.assignment_id,
            course_id=assignment.course_id,
            owner_id=assignment.owner_id,
            mode=str(assignment.mode),
            status=str(assignment.status),
            validation_status=str(assignment.validation_status),
            retrieval_architecture=assignment.retrieval_architecture,
            title=assignment.title,
            configuration=assignment.configuration.to_dict(),
            sections=[
                SectionOut(
                    key=str(section.key),
                    position=section.position,
                    content=section.content,
                )
                for section in assignment.sections
            ],
            evidence=[
                EvidenceOut(**item.to_dict(), resolved=item.label not in unresolved)
                for item in assignment.evidence
            ],
            issues=[IssueOut(**issue.to_dict()) for issue in assignment.issues],
            generation=assignment.generation,
            created_at=assignment.created_at,
        )


class AssignmentSummaryOut(BaseModel):
    assignment_id: UUID
    course_id: str
    mode: str
    status: str
    validation_status: str
    title: str
    topic: str
    created_at: datetime

    @classmethod
    def from_domain(cls, summary: AssignmentSummary) -> AssignmentSummaryOut:
        return cls(
            assignment_id=summary.assignment_id,
            course_id=summary.course_id,
            mode=str(summary.mode),
            status=str(summary.status),
            validation_status=str(summary.validation_status),
            title=summary.title,
            topic=summary.topic,
            created_at=summary.created_at,
        )


class AssignmentPage(BaseModel):
    items: list[AssignmentSummaryOut]
    total: int
    limit: int
    offset: int
