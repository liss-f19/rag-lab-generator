"""Markdown export of an assignment with its source evidence (FR-24)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from rag_lab_generator.domain.assignments import (
    Assignment,
    AssignmentSection,
    SectionKey,
)

_LIST_HEADINGS = (
    (SectionKey.PREREQUISITES, "Prerequisites"),
    (SectionKey.OBJECTIVES, "Objectives"),
    (SectionKey.ENVIRONMENT_AND_TOOLS, "Environment and tools"),
)


def _bullets(items: Iterable[dict[str, Any]]) -> list[str]:
    lines = []
    for item in items:
        labels = item.get("evidence", [])
        cite = " " + " ".join(f"[{label}]" for label in labels) if labels else ""
        lines.append(f"- {item['text']}{cite}")
    return lines


def _sections(assignment: Assignment, key: SectionKey) -> list[AssignmentSection]:
    found = [section for section in assignment.sections if section.key is key]
    return sorted(found, key=lambda section: section.position)


def _task_lines(task: AssignmentSection) -> list[str]:
    content = task.content
    points = f" ({content['points']} p.)" if content.get("points") else ""
    lines = [f"### Stage {task.position + 1}: {content['title']}{points}", ""]
    if content.get("description"):
        lines += [content["description"], ""]
    return lines + _bullets(content.get("requirements", [])) + [""]


def _source_lines(assignment: Assignment) -> list[str]:
    used = {
        label
        for section in assignment.sections
        for item in section.content.get("items", [])
        + section.content.get("requirements", [])
        for label in item.get("evidence", [])
    }
    lines = ["## Sources", ""]
    for evidence in assignment.evidence:
        if evidence.label not in used:
            continue
        location = " > ".join(evidence.section_path) or "document"
        excerpt = " ".join(evidence.excerpt.split())
        if len(excerpt) > 300:
            excerpt = excerpt[:297] + "..."
        lines.append(
            f"- **[{evidence.label}]** {evidence.filename}, {location} "
            f"({evidence.knowledge_base}): “{excerpt}”"
        )
    return lines + [""]


def to_markdown(assignment: Assignment) -> str:
    configuration = assignment.configuration
    lines = [
        f"# {assignment.title}",
        "",
        f"*Course: {assignment.course_id} · Topic: {configuration.topic} · "
        f"Difficulty: {configuration.difficulty} · "
        f"Duration: {configuration.expected_duration_minutes} min*",
        "",
    ]
    for key, heading in _LIST_HEADINGS:
        for section in _sections(assignment, key):
            lines += (
                [f"## {heading}", ""]
                + _bullets(section.content.get("items", []))
                + [""]
            )

    tasks = _sections(assignment, SectionKey.TASKS)
    if tasks:
        lines += ["## Tasks", ""]
    for task in tasks:
        lines += _task_lines(task)

    for section in _sections(assignment, SectionKey.SUBMISSION_REQUIREMENTS):
        lines += ["## Submission requirements", ""]
        lines += _bullets(section.content.get("items", [])) + [""]

    for section in _sections(assignment, SectionKey.ASSESSMENT_RUBRIC):
        lines += ["## Assessment rubric", "", "| Criterion | Points |", "|---|---|"]
        lines += [
            f"| {item['criterion']} | {item['points']} |"
            for item in section.content.get("items", [])
        ]
        lines.append("")
    return "\n".join(lines + _source_lines(assignment))
