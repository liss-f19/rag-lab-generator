"""JobQueue adapters: RQ on Redis, and an in-process queue for development."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from uuid import UUID

from redis import Redis
from rq import Queue

JOB_ENTRY_POINT = "rag_lab_generator.worker.run_job"
logger = logging.getLogger(__name__)


def _log_failure(future: Future[object]) -> None:
    error = future.exception()
    if error is not None:
        logger.error(
            "Background job crashed before it could record a state", exc_info=error
        )


class RQJobQueue:
    """Enqueues the worker entry point by import path; the job id is the RQ id."""

    def __init__(
        self, connection: Redis, queue_name: str, job_timeout_seconds: int
    ) -> None:
        self._queue = Queue(queue_name, connection=connection)
        self._job_timeout = job_timeout_seconds

    def enqueue(self, job_id: UUID) -> None:
        self._queue.enqueue(
            JOB_ENTRY_POINT,
            str(job_id),
            job_id=str(job_id),
            job_timeout=self._job_timeout,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def ping(self) -> None:
        self._queue.connection.ping()


class InlineJobQueue:
    """Runs jobs in the API process, for local development without Redis and tests.

    With background=True jobs run one at a time on a single thread, so a
    request returns 202 at once and the client polls the job, as with the RQ
    worker; with background=False (tests) the job finishes before enqueue
    returns. In this mode the API process opens the vector store, so no
    separate worker may run.
    """

    def __init__(self, run: Callable[[UUID], object], background: bool = False) -> None:
        self._run = run
        self._executor = (
            ThreadPoolExecutor(max_workers=1, thread_name_prefix="inline-jobs")
            if background
            else None
        )

    def enqueue(self, job_id: UUID) -> None:
        if self._executor is None:
            self._run(job_id)
        else:
            future = self._executor.submit(self._run, job_id)
            future.add_done_callback(_log_failure)

    def ping(self) -> None:
        return None
