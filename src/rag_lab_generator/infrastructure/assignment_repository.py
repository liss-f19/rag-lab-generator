"""PostgreSQL repository for generated assignments, their claims and evidence links."""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from rag_lab_generator.domain.assignments import (
    Assignment,
    AssignmentConfiguration,
    AssignmentMode,
    AssignmentSection,
    AssignmentStatus,
    AssignmentSummary,
    Claim,
    EvidenceRef,
    SectionKey,
    SupportStatus,
    ValidationIssue,
    ValidationStatus,
)
from rag_lab_generator.domain.errors import NotFoundError
from rag_lab_generator.infrastructure.orm import (
    AssignmentRow,
    AssignmentSectionRow,
    ClaimEvidenceRow,
    DocumentChunkRow,
    GeneratedClaimRow,
)

_SECTION_ORDER = {key: index for index, key in enumerate(SectionKey)}


class SqlAssignmentRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def add_assignment(self, assignment: Assignment) -> None:
        chunk_by_label = {item.label: item.chunk_id for item in assignment.evidence}
        with self._sessions.begin() as session:
            existing = set(
                session.scalars(
                    select(DocumentChunkRow.chunk_id).where(
                        DocumentChunkRow.chunk_id.in_(list(chunk_by_label.values()))
                    )
                )
            )
            session.add(
                AssignmentRow(
                    assignment_id=assignment.assignment_id,
                    course_id=assignment.course_id,
                    owner_id=assignment.owner_id,
                    mode=str(assignment.mode),
                    status=str(assignment.status),
                    validation_status=str(assignment.validation_status),
                    retrieval_architecture=assignment.retrieval_architecture,
                    configuration=assignment.configuration.to_dict(),
                    title=assignment.title,
                    evidence=[item.to_dict() for item in assignment.evidence],
                    issues=[issue.to_dict() for issue in assignment.issues],
                    generation=dict(assignment.generation),
                    created_at=assignment.created_at,
                )
            )
            session.flush()
            for section in assignment.sections:
                section_id = uuid4()
                session.add(
                    AssignmentSectionRow(
                        section_id=section_id,
                        assignment_id=assignment.assignment_id,
                        section_key=str(section.key),
                        position=section.position,
                        content=section.content,
                    )
                )
                session.flush()
                for position, claim in enumerate(section.claims):
                    claim_id = uuid4()
                    session.add(
                        GeneratedClaimRow(
                            claim_id=claim_id,
                            section_id=section_id,
                            position=position,
                            claim_text=claim.text,
                            claim_type=claim.claim_type,
                            support_status=str(claim.support_status),
                            is_mandatory=claim.is_mandatory,
                        )
                    )
                    session.flush()
                    for label in claim.evidence_labels:
                        chunk_id = chunk_by_label.get(label)
                        session.add(
                            ClaimEvidenceRow(
                                evidence_id=uuid4(),
                                claim_id=claim_id,
                                chunk_id=chunk_id if chunk_id in existing else None,
                                evidence_label=label,
                                relation="supports",
                            )
                        )

    def get_assignment(self, assignment_id: UUID) -> Assignment:
        with self._sessions() as session:
            row = session.get(AssignmentRow, assignment_id)
            if row is None:
                raise NotFoundError(
                    "Assignment not found.",
                    details={"assignment_id": str(assignment_id)},
                )
            section_rows = session.scalars(
                select(AssignmentSectionRow).where(
                    AssignmentSectionRow.assignment_id == assignment_id
                )
            ).all()
            claim_rows = session.scalars(
                select(GeneratedClaimRow)
                .where(
                    GeneratedClaimRow.section_id.in_(
                        [s.section_id for s in section_rows]
                    )
                )
                .order_by(GeneratedClaimRow.position)
            ).all()
            links = session.execute(
                select(
                    ClaimEvidenceRow.claim_id, ClaimEvidenceRow.evidence_label
                ).where(ClaimEvidenceRow.claim_id.in_([c.claim_id for c in claim_rows]))
            ).all()
            labels: dict[UUID, list[str]] = defaultdict(list)
            for claim_id, label in links:
                labels[claim_id].append(label)
            claims: dict[UUID, list[Claim]] = defaultdict(list)
            for claim in claim_rows:
                claims[claim.section_id].append(
                    Claim(
                        text=claim.claim_text,
                        claim_type=claim.claim_type,
                        is_mandatory=claim.is_mandatory,
                        evidence_labels=tuple(sorted(labels[claim.claim_id])),
                        support_status=SupportStatus(claim.support_status),
                    )
                )
            sections = sorted(
                (
                    AssignmentSection(
                        key=SectionKey(section.section_key),
                        position=section.position,
                        content=dict(section.content),
                        claims=tuple(claims[section.section_id]),
                    )
                    for section in section_rows
                ),
                key=lambda section: (_SECTION_ORDER[section.key], section.position),
            )
            return Assignment(
                assignment_id=row.assignment_id,
                course_id=row.course_id,
                owner_id=row.owner_id,
                mode=AssignmentMode(row.mode),
                status=AssignmentStatus(row.status),
                validation_status=ValidationStatus(row.validation_status),
                retrieval_architecture=row.retrieval_architecture,
                configuration=AssignmentConfiguration.from_dict(row.configuration),
                title=row.title,
                sections=tuple(sections),
                evidence=tuple(EvidenceRef.from_dict(item) for item in row.evidence),
                issues=tuple(ValidationIssue(**issue) for issue in row.issues),
                generation=dict(row.generation or {}),
                created_at=row.created_at,
            )

    def list_assignments(
        self, owner_id: UUID | None, limit: int, offset: int
    ) -> tuple[list[AssignmentSummary], int]:
        conditions = [] if owner_id is None else [AssignmentRow.owner_id == owner_id]
        with self._sessions() as session:
            total = session.scalar(
                select(func.count())  # pylint: disable=not-callable
                .select_from(AssignmentRow)
                .where(*conditions)
            )
            rows = session.scalars(
                select(AssignmentRow)
                .where(*conditions)
                .order_by(AssignmentRow.created_at.desc(), AssignmentRow.assignment_id)
                .limit(limit)
                .offset(offset)
            ).all()
            return [
                AssignmentSummary(
                    assignment_id=row.assignment_id,
                    course_id=row.course_id,
                    owner_id=row.owner_id,
                    mode=AssignmentMode(row.mode),
                    status=AssignmentStatus(row.status),
                    validation_status=ValidationStatus(row.validation_status),
                    title=row.title,
                    topic=str((row.configuration or {}).get("topic", "")),
                    created_at=row.created_at,
                )
                for row in rows
            ], int(total or 0)

    def unresolved_labels(self, assignment_id: UUID) -> set[str]:
        """Evidence labels whose source fragment no longer exists (NFR-10)."""
        with self._sessions() as session:
            rows = session.execute(
                select(ClaimEvidenceRow.evidence_label)
                .join(
                    GeneratedClaimRow,
                    GeneratedClaimRow.claim_id == ClaimEvidenceRow.claim_id,
                )
                .join(
                    AssignmentSectionRow,
                    AssignmentSectionRow.section_id == GeneratedClaimRow.section_id,
                )
                .where(
                    AssignmentSectionRow.assignment_id == assignment_id,
                    ClaimEvidenceRow.chunk_id.is_(None),
                )
            ).all()
            return {label for (label,) in rows}
