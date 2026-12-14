"""Service health and readiness."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status

from rag_lab_generator import __version__
from rag_lab_generator.api.deps import ContainerDep
from rag_lab_generator.api.schemas import HealthOut
from rag_lab_generator.infrastructure.db import ping

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


def _model_label(provider: str, model: str, api_model: str | None) -> str:
    """The configured model; with "auto" the worker chooses when it starts."""
    if provider == "openai":
        return f"openai:{api_model or model}"
    if provider == "auto":
        fallback = f" or openai:{api_model}" if api_model else ""
        return f"ollama:{model}{fallback}"
    return f"{provider}:{model}"


@router.get("/health", response_model=HealthOut, summary="Service health and readiness")
def health(container: ContainerDep, response: Response) -> HealthOut:
    checks: dict[str, str] = {}
    try:
        ping(container.engine)
        checks["database"] = "ok"
    except Exception:  # pylint: disable=broad-exception-caught
        logger.warning("Database health check failed", exc_info=True)
        checks["database"] = "unavailable"
    try:
        container.queue.ping()
        checks["queue"] = "ok"
    except Exception:  # pylint: disable=broad-exception-caught
        logger.warning("Queue health check failed", exc_info=True)
        checks["queue"] = "unavailable"
    healthy = all(value == "ok" for value in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    settings = container.settings
    models = {
        "embedding": _model_label(
            settings.embedding_provider,
            settings.embedding_model,
            settings.openai_embedding_model,
        ),
        "generation": _model_label(
            settings.llm_provider, settings.llm_model, settings.openai_llm_model
        ),
    }
    return HealthOut(
        status="ok" if healthy else "degraded",
        version=__version__,
        checks=checks,
        models=models,
    )
