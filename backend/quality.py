"""Optional quality copy of the agent's steps in Langfuse, to check answers later.

Off unless TRACE_RECIPIENT is set in .env (the privacy notice then names that recipient). Only the redacted text
that the model sees is in a trace. Needs LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL.
"""
import logging
import os

log = logging.getLogger("quality")
_handler = None


def on() -> bool:
    return bool(os.environ.get("TRACE_RECIPIENT", "").strip() and os.environ.get("LANGFUSE_PUBLIC_KEY")
                and os.environ.get("LANGFUSE_SECRET_KEY"))


def config(thread_id: str) -> dict:
    """Extra LangGraph config for one run, or {} when the copy is off or Langfuse is not installed."""
    global _handler
    if not on():
        return {}
    try:
        if _handler is None:
            from langfuse.langchain import CallbackHandler
            _handler = CallbackHandler()
    except Exception as error:                      # never stop the desk because tracing is broken
        log.warning("Langfuse is not available (%s)", type(error).__name__)
        return {}
    return {"callbacks": [_handler], "run_name": "support-request",
            "metadata": {"langfuse_session_id": thread_id, "langfuse_tags": ["support-desk"]}}


def flush() -> None:
    if _handler is None:
        return
    try:
        from langfuse import get_client
        get_client().flush()
    except Exception:
        pass
