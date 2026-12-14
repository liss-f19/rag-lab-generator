"""Assignment generation: validation rules, the service, storage and export."""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from rag_lab_generator.domain.assignments import (
    AssignmentConfiguration,
    AssignmentMode,
    AssignmentStatus,
    EvidenceRef,
    SectionKey,
    SupportStatus,
    ValidationStatus,
)
from rag_lab_generator.domain.models import (
    DocumentFilter,
    DocumentMetadata,
    EvidenceCandidate,
    KnowledgeBaseRole,
    User,
    UserRole,
)
from rag_lab_generator.domain.ports import LanguageModelResult
from rag_lab_generator.generation.export import to_markdown
from rag_lab_generator.generation.prompts import build_messages
from rag_lab_generator.generation.schema import AssignmentDraft
from rag_lab_generator.generation.service import (
    COURSE_RULES_QUERY,
    AssignmentGenerationService,
)
from rag_lab_generator.generation.validator import DraftValidator, normalise_labels
from rag_lab_generator.infrastructure.embeddings import HashingEmbeddingClient
from rag_lab_generator.infrastructure.fake_llm import FakeLanguageModel
from rag_lab_generator.ingestion.chunking import StructuredChunker
from rag_lab_generator.ingestion.service import IngestionService
from rag_lab_generator.retrieval.vector import VectorRetrievalStrategy
from tests.conftest import AppEnvironment, build_environment

MUTEX = b"""# Synchronization
## Mutex
A mutex protects a critical section so that only one thread enters it.
Call pthread_mutex_lock before the critical section and pthread_mutex_unlock after it.
## Condition variables
A condition variable lets a thread wait until another thread signals a change of state.
"""


def _evidence(label: str, base: KnowledgeBaseRole, text: str) -> EvidenceRef:
    return EvidenceRef(
        label, uuid4(), uuid4(), "notes.md", base, ("Sync",), None, text, 0.5
    )


EVIDENCE = [
    _evidence(
        "E1",
        KnowledgeBaseRole.PRIMARY,
        "A mutex protects a critical section of threads.",
    ),
    _evidence("E2", KnowledgeBaseRole.PRIMARY, "Compile programs with gcc on Linux."),
    _evidence(
        "E3", KnowledgeBaseRole.SUPPLEMENTARY, "Background on semaphores and monitors."
    ),
]


def _draft(**overrides: object) -> AssignmentDraft:
    values: dict[str, object] = {
        "title": "Mutex lab",
        "prerequisites": [{"text": "Know what a mutex protects", "evidence": ["E1"]}],
        "objectives": [{"text": "Protect a critical section", "evidence": ["E1"]}],
        "environment_and_tools": [
            {"text": "Compile with gcc on Linux", "evidence": ["E2"]}
        ],
        "tasks": [
            {
                "title": "Protect the counter",
                "description": "Threads share a counter.",
                "points": 5,
                "requirements": [
                    {
                        "text": "Protect the critical section with a mutex",
                        "evidence": ["[E1]"],
                    }
                ],
            }
        ],
        "submission_requirements": [
            {"text": "Submit the source code", "evidence": ["E2"]}
        ],
        "assessment_rubric": [{"criterion": "Stage 1", "points": 5}],
    }
    values.update(overrides)
    return AssignmentDraft.model_validate(values)


def _codes(outcome) -> set[tuple[str, str]]:  # type: ignore[no-untyped-def]
    return {(issue.severity, issue.code) for issue in outcome.issues}


def test_labels_are_normalised() -> None:
    assert normalise_labels(["[E1]", "e2, E3", "E1", "source 4"]) == ["E1", "E2", "E3"]


def test_a_well_cited_draft_passes() -> None:
    outcome = DraftValidator(EVIDENCE).validate(_draft())
    assert not outcome.blocked
    assert not [issue for issue in outcome.issues if issue.severity == "error"]
    keys = [section.key for section in outcome.sections]
    assert keys[0] is SectionKey.TITLE and keys[-1] is SectionKey.ASSESSMENT_RUBRIC
    task = next(
        section for section in outcome.sections if section.key is SectionKey.TASKS
    )
    assert task.content["requirements"][0]["evidence"] == ["E1"]
    assert task.claims[0].is_mandatory
    assert task.claims[0].support_status is SupportStatus.PENDING


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"objectives": []}, ("error", "MISSING_SECTION")),
        ({"tasks": []}, ("error", "MISSING_SECTION")),
        ({"assessment_rubric": []}, ("error", "MISSING_SECTION")),
        ({"title": "  "}, ("error", "MISSING_SECTION")),
        (
            {
                "tasks": [
                    {"title": "T", "description": "", "points": 1, "requirements": []}
                ]
            },
            ("error", "MISSING_SECTION"),
        ),
        (
            {
                "environment_and_tools": [
                    {"text": "Compile with gcc", "evidence": ["E9"]}
                ]
            },
            ("error", "INVALID_REFERENCE"),
        ),
        (
            {"environment_and_tools": [{"text": "Compile with gcc", "evidence": []}]},
            ("error", "MISSING_EVIDENCE"),
        ),
        (
            {"environment_and_tools": [{"text": "Use semaphores", "evidence": ["E3"]}]},
            ("error", "SUPPLEMENTARY_ONLY"),
        ),
        (
            {"objectives": [{"text": "Learn something", "evidence": []}]},
            ("warning", "MISSING_EVIDENCE"),
        ),
        (
            {
                "objectives": [
                    {
                        "text": "Design distributed consensus protocols carefully",
                        "evidence": ["E1"],
                    }
                ]
            },
            ("warning", "WEAK_SUPPORT"),
        ),
        (
            {"assessment_rubric": [{"criterion": "Stage 1", "points": 3}]},
            ("warning", "RUBRIC_POINTS"),
        ),
        (
            {"assessment_rubric": [{"criterion": "Stage 1", "points": 0}]},
            ("warning", "RUBRIC_POINTS"),
        ),
    ],
)
def test_validation_rules(overrides: dict, expected: tuple[str, str]) -> None:
    outcome = DraftValidator(EVIDENCE).validate(_draft(**overrides))
    assert expected in _codes(outcome)
    assert outcome.blocked == (expected[0] == "error")


def test_prompt_lists_evidence_with_authority_and_location() -> None:
    configuration = AssignmentConfiguration(
        "os", "Mutexes", ("Protect data",), expected_duration_minutes=150
    )
    system, user = build_messages(configuration, EVIDENCE)
    assert "PRIMARY" in system
    assert "[E1] PRIMARY | notes.md | Sync" in user
    assert "[E3] SUPPLEMENTARY" in user
    assert "Write 4 tasks" in user
    assert "Learning outcomes: Protect data" in user


class _ScriptedModel:
    def __init__(self, data: dict) -> None:
        self.data = data

    @property
    def model_id(self) -> str:
        return "scripted"

    def generate_json(
        self, system: str, user: str, schema: dict
    ) -> LanguageModelResult:
        del system, user, schema
        return LanguageModelResult(
            data=self.data, prompt_tokens=10, completion_tokens=5
        )


def _environment(
    tmp_path: Path, *documents: tuple[bytes, KnowledgeBaseRole]
) -> tuple[AppEnvironment, User, VectorRetrievalStrategy, IngestionService]:
    env = build_environment(tmp_path, inline=False)
    user = User(uuid4(), "teacher@example.edu", "Teacher", UserRole.INSTRUCTOR)
    env.container.users.add_user(user)
    embedder = HashingEmbeddingClient(256)
    ingestion = IngestionService(
        documents=env.container.documents,
        files=env.container.files,
        chunker=StructuredChunker(400, 50),
        embedder=embedder,
        index=env.index,
    )
    for data, base in documents:
        document, _ = env.container.document_service.upload(
            filename="notes.md",
            data=data,
            metadata=DocumentMetadata(course_id="os", knowledge_base=base),
            user=user,
        )
        ingestion.ingest(document.document_id)
    strategy = VectorRetrievalStrategy(
        documents=env.container.documents, embedder=embedder, index=env.index
    )
    return env, user, strategy, ingestion


def _service(
    env: AppEnvironment, strategy: VectorRetrievalStrategy, llm: Any
) -> AssignmentGenerationService:
    return AssignmentGenerationService(
        strategy=strategy,
        llm=llm,
        assignments=env.container.assignments,
        embedding_model="hashing-bow-256",
        mandatory_top_k=4,
        context_top_k=2,
    )


CONFIGURATION = AssignmentConfiguration(
    course_id="os",
    topic="mutex critical section threads",
    learning_outcomes=("Use a mutex",),
)


def test_generation_stores_a_complete_assignment(tmp_path: Path) -> None:
    env, user, strategy, _ = _environment(tmp_path, (MUTEX, KnowledgeBaseRole.PRIMARY))
    result = _service(env, strategy, FakeLanguageModel()).generate(
        CONFIGURATION, user.user_id, AssignmentMode.OFFICIAL
    )
    assert (result["status"], result["validation_status"]) == ("complete", "passed")
    assert result["generation"]["prompt_version"] == "assignment-v2"
    assert result["generation"]["generation_model"] == "fake-template"

    assignment = env.container.assignments.get_assignment(UUID(result["assignment_id"]))
    assert assignment.status is AssignmentStatus.COMPLETE
    assert assignment.title == "Laboratory: mutex critical section threads"
    assert assignment.evidence[0].label == "E1"
    tasks = [
        section for section in assignment.sections if section.key is SectionKey.TASKS
    ]
    assert tasks and tasks[0].claims[0].evidence_labels
    assert not env.container.assignments.unresolved_labels(assignment.assignment_id)

    summaries, total = env.container.assignments.list_assignments(user.user_id, 10, 0)
    assert total == 1 and summaries[0].topic == CONFIGURATION.topic
    assert env.container.assignments.list_assignments(uuid4(), 10, 0)[1] == 0

    markdown = to_markdown(assignment)
    assert markdown.startswith("# Laboratory: mutex critical section threads")
    assert "## Tasks" in markdown and "## Sources" in markdown and "[E1]" in markdown


def test_course_rules_get_a_share_of_the_mandatory_evidence() -> None:
    def candidate(name: str) -> EvidenceCandidate:
        return EvidenceCandidate(
            uuid4(), uuid4(), name, KnowledgeBaseRole.PRIMARY, "", (), None, 0.5, 0.5
        )

    topic = [candidate(f"topic{number}") for number in range(12)]
    rules = [topic[0], candidate("rules")]

    class Strategy:
        name = "vector"

        def retrieve(self, query, policy, top_k):  # type: ignore[no-untyped-def]
            del policy
            return (rules if query.text == COURSE_RULES_QUERY else topic)[:top_k]

    service = AssignmentGenerationService(
        strategy=Strategy(),
        llm=FakeLanguageModel(),
        assignments=None,  # type: ignore[arg-type]
        embedding_model="test",
    )
    evidence = service._retrieve(  # pylint: disable=protected-access
        AssignmentConfiguration(course_id="os", topic="Mutexes")
    )
    names = [item.filename for item in evidence]
    assert names[:8] == [f"topic{number}" for number in range(7)] + ["rules"]
    assert len(names) == len(set(names)) == 12


def test_reindexing_leaves_citations_visibly_unresolved(tmp_path: Path) -> None:
    env, user, strategy, ingestion = _environment(
        tmp_path, (MUTEX, KnowledgeBaseRole.PRIMARY)
    )
    result = _service(env, strategy, FakeLanguageModel()).generate(
        CONFIGURATION, user.user_id, AssignmentMode.OFFICIAL
    )
    documents, _ = env.container.documents.list_documents(DocumentFilter(), 10, 0)
    ingestion.ingest(documents[0].document_id)  # new fragment ids replace the old ones
    assert env.container.assignments.unresolved_labels(UUID(result["assignment_id"]))


def test_generation_abstains_without_primary_evidence(tmp_path: Path) -> None:
    env, user, strategy, _ = _environment(
        tmp_path, (MUTEX, KnowledgeBaseRole.SUPPLEMENTARY)
    )
    result = _service(env, strategy, FakeLanguageModel()).generate(
        CONFIGURATION, user.user_id, AssignmentMode.PRACTICE
    )
    assignment = env.container.assignments.get_assignment(UUID(result["assignment_id"]))
    assert assignment.status is AssignmentStatus.INCOMPLETE
    assert assignment.validation_status is ValidationStatus.BLOCKED
    assert [issue.code for issue in assignment.issues] == ["NO_PRIMARY_EVIDENCE"]
    assert assignment.mode is AssignmentMode.PRACTICE
    assert not assignment.sections


def test_unusable_model_output_is_reported(tmp_path: Path) -> None:
    env, user, strategy, _ = _environment(tmp_path, (MUTEX, KnowledgeBaseRole.PRIMARY))
    result = _service(
        env, strategy, _ScriptedModel({"title": 5, "tasks": "none"})
    ).generate(CONFIGURATION, user.user_id, AssignmentMode.OFFICIAL)
    assignment = env.container.assignments.get_assignment(UUID(result["assignment_id"]))
    assert assignment.status is AssignmentStatus.INCOMPLETE
    assert assignment.issues[0].code == "INVALID_OUTPUT_SCHEMA"
    assert assignment.generation["completion_tokens"] == 5


def test_invalid_citations_block_the_assignment(tmp_path: Path) -> None:
    env, user, strategy, _ = _environment(tmp_path, (MUTEX, KnowledgeBaseRole.PRIMARY))
    draft = _draft(
        environment_and_tools=[{"text": "Use a fictional tool", "evidence": ["E42"]}]
    )
    result = _service(env, strategy, _ScriptedModel(draft.model_dump())).generate(
        CONFIGURATION, user.user_id, AssignmentMode.OFFICIAL
    )
    assert result["status"] == "incomplete" and result["errors"] >= 1
