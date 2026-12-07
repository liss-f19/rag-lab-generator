"""Assignment generation use case, executed by the worker (FR-17 to FR-21)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError

from rag_lab_generator.domain.assignments import (
    Assignment,
    AssignmentConfiguration,
    AssignmentMode,
    AssignmentSection,
    AssignmentStatus,
    EvidenceRef,
    SectionKey,
    ValidationIssue,
    ValidationStatus,
)
from rag_lab_generator.domain.models import KnowledgeBaseRole, RetrievalQuery
from rag_lab_generator.domain.policy import EvidencePurpose, SourceAuthorityPolicy
from rag_lab_generator.domain.ports import (
    AssignmentRepository,
    LanguageModelClient,
    RetrievalStrategy,
)
from rag_lab_generator.generation.prompts import PROMPT_VERSION, build_messages
from rag_lab_generator.generation.schema import (
    DRAFT_JSON_SCHEMA,
    OUTPUT_SCHEMA_VERSION,
    AssignmentDraft,
)
from rag_lab_generator.generation.validator import DraftValidator

logger = logging.getLogger(__name__)

# General rules are never similar to a topic such as "condition variables", so
# they get their own query and a share of the mandatory evidence.
COURSE_RULES_QUERY = (
    "Rules for every laboratory assignment: how to submit the solution, "
    "compulsory compiler flags, Makefile"
)
COURSE_RULES_TOP_K = 2


@contextmanager
def _timed(timings: dict[str, float], key: str) -> Iterator[None]:
    started = perf_counter()
    try:
        yield
    finally:
        timings[key] = round((perf_counter() - started) * 1000, 1)


class AssignmentGenerationService:
    """Retrieve evidence, draft with the language model, validate, and store."""

    def __init__(  # pylint: disable=too-many-arguments
        self,
        *,
        strategy: RetrievalStrategy,
        llm: LanguageModelClient,
        assignments: AssignmentRepository,
        embedding_model: str,
        mandatory_top_k: int = 8,
        context_top_k: int = 4,
    ) -> None:
        self._strategy = strategy
        self._llm = llm
        self._assignments = assignments
        self._embedding_model = embedding_model
        self._mandatory_top_k = mandatory_top_k
        self._context_top_k = context_top_k

    def generate(
        self,
        configuration: AssignmentConfiguration,
        owner_id: UUID,
        mode: AssignmentMode,
    ) -> dict[str, Any]:
        timings: dict[str, float] = {}
        generation: dict[str, Any] = {
            "generation_model": self._llm.model_id,
            "embedding_model": self._embedding_model,
            "prompt_version": PROMPT_VERSION,
            "output_schema_version": OUTPUT_SCHEMA_VERSION,
            "retrieval_architecture": self._strategy.name,
        }
        with _timed(timings, "retrieval_ms"):
            evidence = self._retrieve(configuration)
        if any(item.knowledge_base is KnowledgeBaseRole.PRIMARY for item in evidence):
            sections, issues, title = self._draft(
                configuration, evidence, generation, timings
            )
        else:
            # Abstain (FR-21): without primary evidence nothing is generated.
            sections, title = (), configuration.topic
            issues = (
                ValidationIssue(
                    "NO_PRIMARY_EVIDENCE",
                    "error",
                    "The primary course materials contain nothing on this topic.",
                ),
            )

        blocked = any(issue.severity == "error" for issue in issues)
        generation["timings_ms"] = timings
        assignment = Assignment(
            assignment_id=uuid4(),
            course_id=configuration.course_id,
            owner_id=owner_id,
            mode=mode,
            status=AssignmentStatus.INCOMPLETE
            if blocked
            else AssignmentStatus.COMPLETE,
            validation_status=(
                ValidationStatus.BLOCKED if blocked else ValidationStatus.PASSED
            ),
            retrieval_architecture=self._strategy.name,
            configuration=configuration,
            title=title,
            sections=sections,
            evidence=tuple(evidence),
            issues=issues,
            generation=generation,
            created_at=datetime.now(UTC),
        )
        self._assignments.add_assignment(assignment)
        logger.info(
            "Assignment %s generated: %s, %d issues",
            assignment.assignment_id,
            assignment.status,
            len(issues),
        )
        return {
            "assignment_id": str(assignment.assignment_id),
            "status": str(assignment.status),
            "validation_status": str(assignment.validation_status),
            "errors": sum(1 for issue in issues if issue.severity == "error"),
            "warnings": sum(1 for issue in issues if issue.severity == "warning"),
            "evidence_count": len(evidence),
            "tasks": sum(1 for section in sections if section.key is SectionKey.TASKS),
            "generation": generation,
        }

    def _draft(
        self,
        configuration: AssignmentConfiguration,
        evidence: list[EvidenceRef],
        generation: dict[str, Any],
        timings: dict[str, float],
    ) -> tuple[tuple[AssignmentSection, ...], tuple[ValidationIssue, ...], str]:
        """Ask the model for a draft and validate it; returns sections, issues, title."""
        system, user = build_messages(configuration, evidence)
        with _timed(timings, "generation_ms"):
            result = self._llm.generate_json(system, user, DRAFT_JSON_SCHEMA)
        generation["prompt_tokens"] = result.prompt_tokens
        generation["completion_tokens"] = result.completion_tokens
        try:
            draft = AssignmentDraft.model_validate(result.data)
        except ValidationError as exc:
            issue = ValidationIssue(
                "INVALID_OUTPUT_SCHEMA",
                "error",
                f"The model's answer does not match the output schema "
                f"({exc.error_count()} errors).",
            )
            return (), (issue,), configuration.topic
        with _timed(timings, "validation_ms"):
            outcome = DraftValidator(evidence).validate(draft)
        return (
            outcome.sections,
            outcome.issues,
            draft.title.strip() or configuration.topic,
        )

    def _retrieve(self, configuration: AssignmentConfiguration) -> list[EvidenceRef]:
        """Primary evidence first (FR-12), then supplementary context (FR-13)."""
        query = RetrievalQuery(
            course_id=configuration.course_id, text=configuration.retrieval_query()
        )
        primary_only = SourceAuthorityPolicy.for_purpose(EvidencePurpose.MANDATORY)
        mandatory = self._strategy.retrieve(query, primary_only, self._mandatory_top_k)
        rules_top_k = min(COURSE_RULES_TOP_K, self._mandatory_top_k - 1)
        if mandatory and rules_top_k > 0:
            found = {candidate.chunk_id for candidate in mandatory}
            rules = [
                candidate
                for candidate in self._strategy.retrieve(
                    RetrievalQuery(
                        course_id=configuration.course_id, text=COURSE_RULES_QUERY
                    ),
                    primary_only,
                    rules_top_k,
                )
                if candidate.chunk_id not in found
            ]
            mandatory = mandatory[: self._mandatory_top_k - len(rules)] + rules
        context = self._strategy.retrieve(
            query,
            SourceAuthorityPolicy.for_purpose(EvidencePurpose.CONTEXT),
            self._mandatory_top_k + self._context_top_k,
        )
        chosen = list(mandatory)
        seen = {candidate.chunk_id for candidate in chosen}
        for candidate in context:
            if len(chosen) >= self._mandatory_top_k + self._context_top_k:
                break
            if candidate.chunk_id not in seen:
                chosen.append(candidate)
                seen.add(candidate.chunk_id)
        return [
            EvidenceRef(
                label=f"E{number}",
                chunk_id=candidate.chunk_id,
                document_id=candidate.document_id,
                filename=candidate.filename,
                knowledge_base=candidate.knowledge_base,
                section_path=candidate.section_path,
                page_number=candidate.page_number,
                excerpt=candidate.excerpt,
                similarity=candidate.similarity,
            )
            for number, candidate in enumerate(chosen, start=1)
        ]
