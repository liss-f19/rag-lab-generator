"""Versioned prompt for assignment generation (the same for every architecture)."""

from __future__ import annotations

from collections.abc import Sequence

from rag_lab_generator.domain.assignments import AssignmentConfiguration, EvidenceRef

PROMPT_VERSION = "assignment-v2"

SYSTEM_PROMPT = """You write laboratory assignments for a university Operating Systems course.

Rules:
1. Use only the numbered evidence fragments from the course materials. Do not add facts, \
system calls, tools or requirements that the evidence does not contain.
2. Every prerequisite, objective, tool, task requirement and submission rule cites the \
fragments it is based on, by their labels, for example ["E2", "E5"].
3. Task requirements and environment/tools are mandatory requirements: each must cite at \
least one fragment marked PRIMARY.
4. If the evidence does not support an item, leave that item out instead of guessing. Every \
section still needs at least one supported item; for prerequisites, name the concepts or \
earlier tutorials that the fragments build on.
5. Write the assignment in English, in the style of the course's own lab tasks: a short \
story-like task description, then stages that build on each other, each with points.
6. Submission requirements say what students hand in for these tasks and which general \
course rules it must meet, such as compulsory compiler flags. Cite the fragments that state \
those rules. Do not invent deadlines, file names or upload systems.
7. Answer only with JSON that matches the given schema."""


def _evidence_block(evidence: Sequence[EvidenceRef]) -> str:
    lines = []
    for item in evidence:
        location = " > ".join(item.section_path) or "(no section)"
        if item.page_number:
            location += f", page {item.page_number}"
        authority = (
            "PRIMARY" if str(item.knowledge_base) == "primary" else "SUPPLEMENTARY"
        )
        lines.append(f"[{item.label}] {authority} | {item.filename} | {location}")
        lines.append(item.excerpt.strip())
        lines.append("")
    return "\n".join(lines).strip()


def build_messages(
    configuration: AssignmentConfiguration, evidence: Sequence[EvidenceRef]
) -> tuple[str, str]:
    """Return the system and user messages for one generation request."""
    outcomes = "; ".join(configuration.learning_outcomes) or "not specified"
    competencies = "; ".join(configuration.target_competencies) or "not specified"
    stage = configuration.course_stage or "not specified"
    tasks = max(2, min(4, configuration.expected_duration_minutes // 30))
    user = f"""Write one laboratory assignment.

Topic: {configuration.topic}
Learning outcomes: {outcomes}
Target competencies: {competencies}
Difficulty: {configuration.difficulty}
Course stage: {stage}
Expected duration: {configuration.expected_duration_minutes} minutes
Format: {configuration.assignment_format}

Write {tasks} tasks (stages). Give each stage points; the assessment rubric lists one \
criterion per stage with the same points.

Evidence fragments from the course materials:

{_evidence_block(evidence)}"""
    return SYSTEM_PROMPT, user
