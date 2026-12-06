"""Deterministic checks of a generated draft (FR-19 to FR-21).

The checks run before an assignment may be called complete: the required
sections exist, every cited label refers to a retrieved fragment, every
mandatory requirement cites the primary knowledge base, and every other item
cites something. A cheap lexical check flags items whose words barely appear in
their sources; it is a hint for the reviewer, not a judgement of truth.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from rag_lab_generator.domain.assignments import (
    AssignmentSection,
    Claim,
    EvidenceRef,
    SectionKey,
    SupportStatus,
    ValidationIssue,
)
from rag_lab_generator.domain.models import KnowledgeBaseRole
from rag_lab_generator.generation.schema import AssignmentDraft, CitedItem

ERROR = "error"
WARNING = "warning"

_LABEL = re.compile(r"E\d+")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_STOPWORDS = frozenset(
    [
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "each",
        "must",
        "should",
        "will",
        "can",
        "are",
        "was",
        "were",
        "has",
        "have",
        "not",
        "use",
        "using",
        "your",
        "you",
        "its",
        "their",
        "they",
        "them",
        "then",
        "than",
        "which",
        "when",
        "where",
        "what",
        "who",
        "all",
        "any",
        "one",
        "two",
        "three",
        "per",
        "out",
        "via",
        "also",
        "more",
        "most",
        "only",
        "other",
        "some",
        "such",
        "these",
        "those",
        "been",
        "being",
        "does",
        "did",
        "doing",
        "how",
        "why",
        "let",
        "make",
        "made",
        "shall",
        "may",
        "might",
    ]
)
_WEAK_SUPPORT_THRESHOLD = 0.25
_LIST_SECTIONS = (
    (SectionKey.PREREQUISITES, False),
    (SectionKey.OBJECTIVES, False),
    (SectionKey.ENVIRONMENT_AND_TOOLS, True),
    (SectionKey.SUBMISSION_REQUIREMENTS, False),
)


@dataclass(frozen=True)
class ValidationOutcome:
    sections: tuple[AssignmentSection, ...]
    issues: tuple[ValidationIssue, ...]

    @property
    def blocked(self) -> bool:
        return any(issue.severity == ERROR for issue in self.issues)


def normalise_labels(labels: Sequence[str]) -> list[str]:
    found: list[str] = []
    for label in labels:
        for match in _LABEL.findall(str(label).upper()):
            if match not in found:
                found.append(match)
    return found


def _content_words(text: str) -> set[str]:
    return {word.lower() for word in _WORD.findall(text)} - _STOPWORDS


class DraftValidator:
    def __init__(self, evidence: Sequence[EvidenceRef]) -> None:
        self._evidence = {item.label: item for item in evidence}
        self._issues: list[ValidationIssue] = []

    def validate(self, draft: AssignmentDraft) -> ValidationOutcome:
        self._issues = []
        sections: list[AssignmentSection] = []
        if not draft.title.strip():
            self._issue(
                ERROR, "MISSING_SECTION", "The assignment has no title.", "title"
            )
        sections.append(
            AssignmentSection(SectionKey.TITLE, 0, {"text": draft.title.strip()})
        )

        for key, mandatory in _LIST_SECTIONS:
            items: list[CitedItem] = getattr(draft, str(key))
            if not items:
                self._issue(
                    ERROR, "MISSING_SECTION", f"Section '{key}' is empty.", str(key)
                )
            content, claims = self._cited_items(items, str(key), mandatory)
            sections.append(
                AssignmentSection(key, 0, {"items": content}, tuple(claims))
            )

        if not draft.tasks:
            self._issue(
                ERROR, "MISSING_SECTION", "The assignment has no tasks.", "tasks"
            )
        for position, task in enumerate(draft.tasks):
            label = f"task {position + 1}"
            if not task.requirements:
                self._issue(
                    ERROR,
                    "MISSING_SECTION",
                    f"Task {position + 1} has no requirements.",
                    "tasks",
                )
            content, claims = self._cited_items(task.requirements, "tasks", True, label)
            sections.append(
                AssignmentSection(
                    SectionKey.TASKS,
                    position,
                    {
                        "title": task.title.strip(),
                        "description": task.description.strip(),
                        "points": task.points,
                        "requirements": content,
                    },
                    tuple(claims),
                )
            )

        self._check_rubric(draft)
        rubric = [
            {"criterion": item.criterion.strip(), "points": item.points}
            for item in draft.assessment_rubric
        ]
        sections.append(
            AssignmentSection(SectionKey.ASSESSMENT_RUBRIC, 0, {"items": rubric})
        )
        return ValidationOutcome(tuple(sections), tuple(self._issues))

    def _cited_items(
        self,
        items: Sequence[CitedItem],
        section: str,
        mandatory: bool,
        prefix: str | None = None,
    ) -> tuple[list[dict[str, Any]], list[Claim]]:
        content: list[dict[str, Any]] = []
        claims: list[Claim] = []
        for index, item in enumerate(items):
            name = f"{prefix + ', ' if prefix else ''}item {index + 1}"
            labels = normalise_labels(item.evidence)
            known = [label for label in labels if label in self._evidence]
            for unknown in sorted(set(labels) - set(known)):
                self._issue(
                    ERROR,
                    "INVALID_REFERENCE",
                    f"Cites {unknown}, which is not one of the retrieved fragments.",
                    section,
                    name,
                )
            status = self._support_status(item, known, mandatory, section, name)
            content.append(
                {
                    "text": item.text.strip(),
                    "evidence": known,
                    "support_status": str(status),
                    "is_mandatory": mandatory,
                }
            )
            claims.append(
                Claim(
                    text=item.text.strip(),
                    claim_type="mandatory_requirement" if mandatory else "technical",
                    is_mandatory=mandatory,
                    evidence_labels=tuple(known),
                    support_status=status,
                )
            )
        return content, claims

    def _support_status(
        self,
        item: CitedItem,
        known: list[str],
        mandatory: bool,
        section: str,
        name: str,
    ) -> SupportStatus:
        if not known:
            self._issue(
                ERROR if mandatory else WARNING,
                "MISSING_EVIDENCE",
                "No retrieved fragment supports this item.",
                section,
                name,
            )
            return SupportStatus.UNSUPPORTED
        primary = [
            label
            for label in known
            if self._evidence[label].knowledge_base is KnowledgeBaseRole.PRIMARY
        ]
        if mandatory and not primary:
            self._issue(
                ERROR,
                "SUPPLEMENTARY_ONLY",
                "A mandatory requirement cites only supplementary materials.",
                section,
                name,
            )
            return SupportStatus.UNSUPPORTED
        words = _content_words(item.text)
        if len(words) >= 4:
            source_words: set[str] = set()
            for label in known:
                source_words |= _content_words(self._evidence[label].excerpt)
            if len(words & source_words) / len(words) < _WEAK_SUPPORT_THRESHOLD:
                self._issue(
                    WARNING,
                    "WEAK_SUPPORT",
                    "Few words of this item appear in its cited fragments; review it.",
                    section,
                    name,
                )
        return SupportStatus.PENDING

    def _check_rubric(self, draft: AssignmentDraft) -> None:
        if not draft.assessment_rubric:
            self._issue(
                ERROR,
                "MISSING_SECTION",
                "Section 'assessment_rubric' is empty.",
                "rubric",
            )
            return
        rubric_points = sum(item.points for item in draft.assessment_rubric)
        task_points = sum(task.points for task in draft.tasks)
        if rubric_points <= 0:
            self._issue(
                WARNING,
                "RUBRIC_POINTS",
                "The rubric awards no points.",
                "assessment_rubric",
            )
        elif task_points and rubric_points != task_points:
            self._issue(
                WARNING,
                "RUBRIC_POINTS",
                f"The rubric awards {rubric_points} points, the tasks {task_points}.",
                "assessment_rubric",
            )

    def _issue(
        self,
        severity: str,
        code: str,
        message: str,
        section: str | None = None,
        item: str | None = None,
    ) -> None:
        self._issues.append(ValidationIssue(code, severity, message, section, item))
