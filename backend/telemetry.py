"""Best-effort Langfuse observations using non-document metadata."""

import json
import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic
from urllib.parse import quote, urlsplit

LOGGER = logging.getLogger(__name__)
EVENTS = logging.getLogger("uvicorn.error")
CONTEXT: ContextVar[dict] = ContextVar("procurement_telemetry", default={})


def event(name: str, **fields) -> None:
    EVENTS.info(json.dumps({"event": name, **CONTEXT.get(), **fields}, default=str))


def configure_worker_logging() -> None:
    logging.basicConfig(level=logging.WARNING)
    EVENTS.setLevel(logging.INFO)


def enabled() -> bool:
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


@contextmanager
def trace_stage(name: str, run_id: str, **fields):
    token = CONTEXT.set({**CONTEXT.get(), "run_id": run_id, **fields})
    start = monotonic()
    outcome = "completed"
    observation = None
    if enabled():
        try:
            from langfuse import get_client

            client = get_client()
            observation = client.start_observation(
                name=name, as_type="span",
                trace_context={"trace_id": client.create_trace_id(seed=str(run_id))},
                metadata={k: str(v) for k, v in CONTEXT.get().items()},
            )
        except Exception:
            LOGGER.warning("Unable to start policy telemetry.")
    try:
        yield
    except BaseException as exc:
        outcome = type(exc).__name__
        raise
    finally:
        event("stage.finished", stage=name, outcome=outcome, duration_ms=round((monotonic() - start) * 1000))
        CONTEXT.reset(token)
        if observation is not None:
            try:
                observation.end()
            except Exception:
                LOGGER.warning("Unable to close policy telemetry.")


def flush() -> None:
    if enabled():
        try:
            from langfuse import get_client

            get_client().flush()
        except Exception:
            LOGGER.warning("Unable to flush policy telemetry.")


def trace_url(run_id: str) -> str | None:
    project = os.environ.get("LANGFUSE_PROJECT_ID")
    if not enabled() or not project:
        return None
    base = (os.environ.get("LANGFUSE_BASE_URL") or os.environ.get("LANGFUSE_HOST")
            or "https://cloud.langfuse.com").rstrip("/")
    try:
        url = urlsplit(base)
        if url.scheme not in {"http", "https"} or not url.hostname:
            return None
        from langfuse import Langfuse

        trace_id = Langfuse.create_trace_id(seed=run_id)
        return f"{base}/project/{quote(project, safe='')}/traces/{trace_id}"
    except Exception:
        LOGGER.warning("Unable to construct policy trace URL.")
        return None
