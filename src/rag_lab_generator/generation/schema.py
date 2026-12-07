"""The structure the language model must answer with (the output schema, FR-20)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

OUTPUT_SCHEMA_VERSION = "assignment-draft-v1"


class CitedItem(BaseModel):
    text: str
    evidence: list[str] = Field(default_factory=list)


class TaskDraft(BaseModel):
    title: str
    description: str = ""
    points: int = 0
    requirements: list[CitedItem] = Field(default_factory=list)


class RubricItem(BaseModel):
    criterion: str
    points: int = 0


class AssignmentDraft(BaseModel):
    title: str
    prerequisites: list[CitedItem] = Field(default_factory=list)
    objectives: list[CitedItem] = Field(default_factory=list)
    environment_and_tools: list[CitedItem] = Field(default_factory=list)
    tasks: list[TaskDraft] = Field(default_factory=list)
    submission_requirements: list[CitedItem] = Field(default_factory=list)
    assessment_rubric: list[RubricItem] = Field(default_factory=list)


def _cited_list() -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "evidence": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["text", "evidence"],
        },
    }


# Written out without $ref: Ollama turns the schema into a decoding grammar,
# and a flat schema is the most reliably supported form.
DRAFT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "prerequisites": _cited_list(),
        "objectives": _cited_list(),
        "environment_and_tools": _cited_list(),
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "points": {"type": "integer"},
                    "requirements": _cited_list(),
                },
                "required": ["title", "description", "points", "requirements"],
            },
        },
        "submission_requirements": _cited_list(),
        "assessment_rubric": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "criterion": {"type": "string"},
                    "points": {"type": "integer"},
                },
                "required": ["criterion", "points"],
            },
        },
    },
    "required": [
        "title",
        "prerequisites",
        "objectives",
        "environment_and_tools",
        "tasks",
        "submission_requirements",
        "assessment_rubric",
    ],
}
