"""A deterministic stand-in for the language model, for tests and CI.

It builds a schema-valid draft from the evidence listed in the prompt, citing
only primary fragments, so the whole pipeline can run without a model server.
It is not a model: never use it to judge generation quality.
"""

from __future__ import annotations

import re
from typing import Any

from rag_lab_generator.domain.ports import LanguageModelResult

_EVIDENCE = re.compile(
    r"^\[(E\d+)\] (PRIMARY|SUPPLEMENTARY) \| ([^|]+) \| (.+)$", re.MULTILINE
)
_TOPIC = re.compile(r"^Topic: (.+)$", re.MULTILINE)


class FakeLanguageModel:
    @property
    def model_id(self) -> str:
        return "fake-template"

    def generate_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> LanguageModelResult:
        del system, schema
        topic_match = _TOPIC.search(user)
        topic = topic_match.group(1).strip() if topic_match else "the topic"
        primary = [
            (label, location.strip())
            for label, authority, _, location in _EVIDENCE.findall(user)
            if authority == "PRIMARY"
        ] or [("E1", "the course materials")]

        def cite(index: int) -> list[str]:
            return [primary[index % len(primary)][0]]

        tasks = []
        for number in range(min(3, len(primary))):
            label, location = primary[number]
            tasks.append(
                {
                    "title": f"Stage {number + 1}",
                    "description": f"Work through {location}.",
                    "points": 5,
                    "requirements": [
                        {
                            "text": f"Implement what {location} describes.",
                            "evidence": [label],
                        }
                    ],
                }
            )
        data = {
            "title": f"Laboratory: {topic}",
            "prerequisites": [{"text": f"Read {primary[0][1]}.", "evidence": cite(0)}],
            "objectives": [{"text": f"Practise {topic}.", "evidence": cite(0)}],
            "environment_and_tools": [
                {
                    "text": "Linux with a C compiler, as in the course.",
                    "evidence": cite(0),
                }
            ],
            "tasks": tasks,
            "submission_requirements": [
                {"text": "Submit the source code of every stage.", "evidence": cite(1)}
            ],
            "assessment_rubric": [
                {"criterion": task["title"], "points": task["points"]} for task in tasks
            ],
        }
        return LanguageModelResult(
            data=data, prompt_tokens=len(user.split()), completion_tokens=0
        )
