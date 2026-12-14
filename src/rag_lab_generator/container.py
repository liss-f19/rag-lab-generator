"""Composition root: builds the adapters and services for the API and the worker."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cache
from typing import Protocol
from uuid import UUID

from redis import Redis
from sqlalchemy import Engine

from rag_lab_generator.application.assignments import AssignmentService
from rag_lab_generator.application.auth import AuthService
from rag_lab_generator.application.documents import DocumentService
from rag_lab_generator.application.jobs import JobRunner, JobService
from rag_lab_generator.config import Settings
from rag_lab_generator.domain.assignments import AssignmentConfiguration, AssignmentMode
from rag_lab_generator.domain.errors import InvalidRequestError
from rag_lab_generator.domain.models import Job, JobType
from rag_lab_generator.domain.ports import (
    AssignmentRepository,
    DocumentRepository,
    EmbeddingClient,
    FileStorage,
    JobRepository,
    LanguageModelClient,
    VectorIndex,
)
from rag_lab_generator.generation.service import AssignmentGenerationService
from rag_lab_generator.infrastructure.assignment_repository import (
    SqlAssignmentRepository,
)
from rag_lab_generator.infrastructure.db import create_db_engine, create_session_factory
from rag_lab_generator.infrastructure.embeddings import (
    HashingEmbeddingClient,
    OpenAIEmbeddingClient,
)
from rag_lab_generator.infrastructure.fake_llm import FakeLanguageModel
from rag_lab_generator.infrastructure.files import LocalFileStorage
from rag_lab_generator.infrastructure.ollama import (
    OllamaEmbeddingClient,
    OllamaLanguageModel,
    ollama_has_model,
)
from rag_lab_generator.infrastructure.openai_llm import OpenAILanguageModel
from rag_lab_generator.infrastructure.queue import InlineJobQueue, RQJobQueue
from rag_lab_generator.infrastructure.repositories import (
    SqlDocumentRepository,
    SqlJobRepository,
    SqlUserRepository,
)
from rag_lab_generator.infrastructure.security import TokenService
from rag_lab_generator.ingestion.chunking import StructuredChunker
from rag_lab_generator.ingestion.service import IngestionService
from rag_lab_generator.retrieval.service import RetrievalService
from rag_lab_generator.retrieval.vector import VectorRetrievalStrategy

logger = logging.getLogger(__name__)


class PingableQueue(Protocol):
    def enqueue(self, job_id: UUID) -> None: ...

    def ping(self) -> None: ...


@dataclass
class Container:  # pylint: disable=too-many-instance-attributes
    settings: Settings
    engine: Engine
    users: SqlUserRepository
    documents: SqlDocumentRepository
    jobs: SqlJobRepository
    assignments: SqlAssignmentRepository
    files: LocalFileStorage
    tokens: TokenService
    queue: PingableQueue
    job_service: JobService
    document_service: DocumentService
    assignment_service: AssignmentService
    auth_service: AuthService


def _use_api_instead_of_ollama(
    settings: Settings, ollama_model: str, api_model: str | None
) -> bool:
    """Resolve the "auto" provider.

    The API needs an explicit base URL here, so that a key meant for another
    server is never sent to the default OpenAI address.
    """
    key = settings.openai_api_key
    if not (key and key.get_secret_value() and settings.openai_base_url and api_model):
        return False
    if ollama_has_model(settings.ollama_base_url, ollama_model):
        return False
    logger.warning(
        "Ollama model %s is unavailable; using the API model %s.",
        ollama_model,
        api_model,
    )
    return True


def _api_key(settings: Settings, variable: str) -> str:
    key = settings.openai_api_key
    if key is None or not key.get_secret_value():
        raise RuntimeError(f"OPENAI_API_KEY is required when {variable}=openai")
    return key.get_secret_value()


def build_embedder(settings: Settings) -> EmbeddingClient:
    provider = settings.embedding_provider
    if provider == "hashing":
        return HashingEmbeddingClient(settings.hashing_dimensions)
    if provider == "openai" or (
        provider == "auto"
        and _use_api_instead_of_ollama(
            settings, settings.embedding_model, settings.openai_embedding_model
        )
    ):
        return OpenAIEmbeddingClient(
            api_key=_api_key(settings, "EMBEDDING_PROVIDER"),
            model=settings.openai_embedding_model or settings.embedding_model,
            timeout_seconds=settings.openai_timeout_seconds,
            max_retries=settings.openai_max_retries,
            base_url=settings.openai_base_url or None,
        )
    return OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model=settings.embedding_model,
        timeout_seconds=settings.ollama_timeout_seconds,
    )


def build_language_model(settings: Settings) -> LanguageModelClient:
    provider = settings.llm_provider
    if provider == "fake":
        return FakeLanguageModel()
    if provider == "openai" or (
        provider == "auto"
        and _use_api_instead_of_ollama(
            settings, settings.llm_model, settings.openai_llm_model
        )
    ):
        return OpenAILanguageModel(
            api_key=_api_key(settings, "LLM_PROVIDER"),
            model=settings.openai_llm_model or settings.llm_model,
            timeout_seconds=settings.openai_llm_timeout_seconds,
            max_retries=settings.openai_max_retries,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.openai_llm_max_output_tokens,
            base_url=settings.openai_base_url or None,
        )
    return OllamaLanguageModel(
        base_url=settings.ollama_base_url,
        model=settings.llm_model,
        timeout_seconds=settings.ollama_timeout_seconds,
        num_ctx=settings.llm_num_ctx,
        temperature=settings.llm_temperature,
        max_output_tokens=settings.llm_max_output_tokens,
    )


def build_job_runner(  # pylint: disable=too-many-arguments,too-many-locals
    settings: Settings,
    *,
    documents: DocumentRepository,
    jobs: JobRepository,
    assignments: AssignmentRepository,
    files: FileStorage,
    index: VectorIndex,
    embedder: EmbeddingClient,
    llm: LanguageModelClient,
) -> JobRunner:
    ingestion = IngestionService(
        documents=documents,
        files=files,
        chunker=StructuredChunker(
            settings.chunk_max_chars, settings.chunk_overlap_chars
        ),
        embedder=embedder,
        index=index,
    )
    strategy = VectorRetrievalStrategy(
        documents=documents, embedder=embedder, index=index
    )
    retrieval = RetrievalService(strategy, embedder.model_id)
    generation = AssignmentGenerationService(
        strategy=strategy,
        llm=llm,
        assignments=assignments,
        embedding_model=embedder.model_id,
        mandatory_top_k=settings.generation_mandatory_top_k,
        context_top_k=settings.generation_context_top_k,
    )

    def ingest(job: Job) -> dict[str, object]:
        if job.document_id is None:
            raise InvalidRequestError("Ingestion job without a document.")
        return ingestion.ingest(job.document_id)

    def index_course(job: Job) -> dict[str, object]:
        if job.course_id is None:
            raise InvalidRequestError("Indexing job without a course.")
        return ingestion.index_course(job.course_id)

    def retrieve(job: Job) -> dict[str, object]:
        if job.course_id is None:
            raise InvalidRequestError("Retrieval job without a course.")
        return retrieval.run(job.course_id, job.parameters)

    def generate(job: Job) -> dict[str, object]:
        configuration = AssignmentConfiguration.from_dict(
            job.parameters["configuration"]
        )
        mode = AssignmentMode(job.parameters.get("mode", AssignmentMode.OFFICIAL))
        return generation.generate(configuration, job.requested_by, mode)

    return JobRunner(
        jobs,
        {
            JobType.DOCUMENT_INGESTION: ingest,
            JobType.COURSE_INDEXING: index_course,
            JobType.RETRIEVAL: retrieve,
            JobType.ASSIGNMENT_GENERATION: generate,
        },
    )


def build_worker_runner(settings: Settings) -> JobRunner:
    # Imported here so that the API process never loads Chroma in RQ mode.
    # pylint: disable-next=import-outside-toplevel
    from rag_lab_generator.infrastructure.chroma_index import ChromaVectorIndex

    sessions = create_session_factory(create_db_engine(settings.database_url))
    return build_job_runner(
        settings,
        documents=SqlDocumentRepository(sessions),
        jobs=SqlJobRepository(sessions),
        assignments=SqlAssignmentRepository(sessions),
        files=LocalFileStorage(settings.file_storage_dir),
        index=ChromaVectorIndex(settings.chroma_persist_directory),
        embedder=build_embedder(settings),
        llm=build_language_model(settings),
    )


def _default_queue(settings: Settings) -> PingableQueue:
    if settings.queue_backend == "inline":

        @cache
        def runner() -> JobRunner:
            # Chroma is opened on the first job, not at start-up.
            return build_worker_runner(settings)

        # One background thread: requests return at once, as with a worker,
        # and only that thread ever writes to the vector store.
        return InlineJobQueue(lambda job_id: runner().run(job_id), background=True)
    return RQJobQueue(
        Redis.from_url(settings.redis_url),
        settings.queue_name,
        settings.job_timeout_seconds,
    )


def build_container(
    settings: Settings,
    *,
    engine: Engine | None = None,
    queue: PingableQueue | None = None,
) -> Container:
    """Wire the API-side services; tests may supply their own engine and queue."""
    engine = engine or create_db_engine(settings.database_url)
    sessions = create_session_factory(engine)
    users = SqlUserRepository(sessions)
    documents = SqlDocumentRepository(sessions)
    jobs = SqlJobRepository(sessions)
    assignments = SqlAssignmentRepository(sessions)
    files = LocalFileStorage(settings.file_storage_dir)
    tokens = TokenService(
        settings.token_signing_key.get_secret_value(), settings.token_ttl_minutes
    )
    queue = queue or _default_queue(settings)
    job_service = JobService(jobs, queue)
    return Container(
        settings=settings,
        engine=engine,
        users=users,
        documents=documents,
        jobs=jobs,
        assignments=assignments,
        files=files,
        tokens=tokens,
        queue=queue,
        job_service=job_service,
        document_service=DocumentService(
            documents=documents,
            files=files,
            jobs=job_service,
            max_upload_bytes=settings.max_upload_bytes,
        ),
        assignment_service=AssignmentService(
            assignments=assignments, documents=documents, jobs=job_service
        ),
        auth_service=AuthService(users, tokens),
    )
