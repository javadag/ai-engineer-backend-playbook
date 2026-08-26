"""Langfuse observability helpers.

Design:
- Tracing is opt-in: without LANGFUSE_PUBLIC_KEY/SECRET_KEY nothing initializes
  and every helper degrades to a no-op.
- The CallbackHandler from langfuse.langchain captures every LangGraph node,
  LLM call (tokens + latency), and tool execution as nested spans.
- Trace-level attributes (session_id/user_id/tags) are attached via
  propagate_attributes() wrapping the graph invocation.
"""

import logging
from contextlib import nullcontext
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_client: Any | None = None
_init_attempted = False


def _initialize_client() -> Any | None:
    global _client, _init_attempted
    if _init_attempted:
        return _client
    _init_attempted = True

    if not settings.LANGFUSE_PUBLIC_KEY or not settings.LANGFUSE_SECRET_KEY:
        logger.info("Langfuse keys not set - tracing disabled.")
        return None

    try:
        from langfuse import Langfuse

        _client = Langfuse(
            public_key=settings.LANGFUSE_PUBLIC_KEY,
            secret_key=settings.LANGFUSE_SECRET_KEY,
            host=settings.LANGFUSE_HOST,
        )
        logger.info("Langfuse tracing enabled -> %s", settings.LANGFUSE_HOST)
    except Exception:
        logger.exception("Failed to initialize Langfuse - continuing without tracing.")
        _client = None
    return _client


def trace_enabled() -> bool:
    return _initialize_client() is not None


def agent_trace_context(
    session_id: str | None = None,
    user_id: str | None = None,
    tags: list[str] | None = None,
):
    """Context manager attaching trace attributes to every span created inside it.

    Returns a no-op context manager when tracing is disabled.
    """
    if not trace_enabled():
        return nullcontext()
    try:
        from langfuse import propagate_attributes

        return propagate_attributes(
            session_id=session_id,
            user_id=user_id,
            tags=tags if tags is not None else ["ai-receptionist"],
        )
    except Exception:
        logger.exception("Could not build Langfuse trace context.")
        return nullcontext()


def agent_callbacks() -> list[Any]:
    """Callbacks capturing graph nodes, LLM generations, and tool runs."""
    if not trace_enabled():
        return []
    try:
        from langfuse.langchain import CallbackHandler

        return [CallbackHandler()]
    except Exception:
        logger.exception("Could not create Langfuse callback handler.")
        return []


def flush_observability() -> None:
    """Flush buffered traces (call on app shutdown so nothing is lost)."""
    client = _initialize_client()
    if client is None:
        return
    try:
        client.flush()
        logger.info("Langfuse traces flushed.")
    except Exception:
        logger.exception("Langfuse flush failed.")
