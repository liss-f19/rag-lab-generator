"""Assignment entities and value objects (FR-10, FR-18 to FR-22)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from rag_lab_generator.domain.models import KnowledgeBaseRole


class AssignmentMode(StrEnum):
    OFFICIAL = "official"
    PRACTICE = "practice"


class AssignmentStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"


class ValidationStatus(StrEnum):
    PASSED = "passed"
    BLOCKED = "blocked"


class SectionKey(StrEnum):
    TITLE = "title"
    PREREQUISITES = "prerequisites"
    OBJECTIVES = "objectives"
    ENVIRONMENT_AND_TOOLS = "environment_and_tools"
    TASKS = "tasks"
    SUBMISSION_REQUIREMENTS = "submission_requirements"
    ASSESSMENT_RUBRIC = "assessment_rubric"


class SupportStatus(StrEnum):
    """Planned schema values; `pending` means no semantic check has run yet."""

    PENDING = "pending"
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class AssignmentConfiguration:  # pylint: disable=too-many-instance-attributes
    """The pedagogical request of FR-10."""

    course_id: str
    topic: str
    learning_outcomes: tuple[str, ...] = ()
    difficulty: str = "intermediate"
    course_stage: str | None = None
    target_competencies: tuple[str, ...] = ()
    expected_duration_minutes: int = 120
    assignment_format: str = "individual_lab"

    def to_dict(self) -> dict[str, Any]:
        return {
            "course_id": self.course_id,
            "topic": self.topic,
            "learning_outcomes": list(self.learning_outcomes),
            "difficulty": self.difficulty,
            "course_stage": self.course_stage,
            "target_competencies": list(self.target_competencies),
            "expected_duration_minutes": self.expected_duration_minutes,
            "assignment_format": self.assignment_format,
        }

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> AssignmentConfiguration:
        return cls(
            course_id=str(values["course_id"]),
            topic=str(values["topic"]),
            learning_outcomes=tuple(values.get("learning_outcomes") or ()),
            difficulty=str(values.get("difficulty") or "intermediate"),
            course_stage=values.get("course_stage"),
            target_competencies=tuple(values.get("target_competencies") or ()),
            expected_duration_minutes=int(
                values.get("expected_duration_minutes") or 120
            ),
            assignment_format=str(values.get("assignment_format") or "individual_lab"),
        )

    def retrieval_query(self) -> str:
        parts = [self.topic]
        if self.learning_outcomes:
            parts.append("Learning outcomes: " + "; ".join(self.learning_outcomes))
        if self.target_competencies:
            parts.append("Competencies: " + "; ".join(self.target_competencies))
        if self.course_stage:
            parts.append("Course stage: " + self.course_stage)
        return ". ".join(parts)


@dataclass(frozen=True)
class EvidenceRef:  # pylint: disable=too-many-instance-attributes
    """A retrieved fragment shown to the model under a short label such as E3."""

    label: str
    chunk_id: UUID
    document_id: UUID
    filename: str
    knowledge_base: KnowledgeBaseRole
    section_path: tuple[str, ...]
    page_number: int | None
    excerpt: str
    similarity: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "chunk_id": str(self.chunk_id),
            "document_id": str(self.document_id),
            "filename": self.filename,
            "knowledge_base": str(self.knowledge_base),
            "section_path": list(self.section_path),
            "page_number": self.page_number,
            "excerpt": self.excerpt,
            "similarity": self.similarity,
        }

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> EvidenceRef:
        return cls(
            label=str(values["label"]),
            chunk_id=UUID(str(values["chunk_id"])),
            document_id=UUID(str(values["document_id"])),
            filename=str(values["filename"]),
            knowledge_base=KnowledgeBaseRole(values["knowledge_base"]),
            section_path=tuple(values.get("section_path") or ()),
            page_number=values.get("page_number"),
            excerpt=str(values["excerpt"]),
            similarity=float(values.get("similarity") or 0.0),
        )


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    severity: str  # "error" blocks the assignment, "warning" does not
    message: str
    section: str | None = None
    item: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "section": self.section,
            "item": self.item,
        }


@dataclass(frozen=True)
class Claim:
    """One cited statement of a section (a requirement, an objective, a tool...)."""

    text: str
    claim_type: str  # technical | mandatory_requirement | other
    is_mandatory: bool
    evidence_labels: tuple[str, ...]
    support_status: SupportStatus = SupportStatus.PENDING


@dataclass(frozen=True)
class AssignmentSection:
    key: SectionKey
    position: int
    content: dict[str, Any]
    claims: tuple[Claim, ...] = ()


@dataclass(frozen=True)
class Assignment:  # pylint: disable=too-many-instance-attributes
    assignment_id: UUID
    course_id: str
    owner_id: UUID
    mode: AssignmentMode
    status: AssignmentStatus
    validation_status: ValidationStatus
    retrieval_architecture: str
    configuration: AssignmentConfiguration
    title: str
    sections: tuple[AssignmentSection, ...]
    evidence: tuple[EvidenceRef, ...]
    issues: tuple[ValidationIssue, ...]
    generation: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None


@dataclass(frozen=True)
class AssignmentSummary:  # pylint: disable=too-many-instance-attributes
    assignment_id: UUID
    course_id: str
    owner_id: UUID
    mode: AssignmentMode
    status: AssignmentStatus
    validation_status: ValidationStatus
    title: str
    topic: str
    created_at: datetime
