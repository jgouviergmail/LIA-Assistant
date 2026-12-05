"""The opaque LangGraph task coordinate, independent of a callback manager's parent."""

from collections.abc import Mapping
from uuid import UUID

from langchain_core.runnables.config import var_child_runnable_config

_CHECKPOINT_NAMESPACE = "langgraph_checkpoint_ns"


def graph_task_id(metadata: Mapping[str, object] | None = None) -> str | None:
    """Read only the task UUID. Names and checkpoint paths never leave the process."""
    if metadata is None or _CHECKPOINT_NAMESPACE not in metadata:
        config = var_child_runnable_config.get()
        metadata = config.get("metadata") if config else None
    namespace = (metadata or {}).get(_CHECKPOINT_NAMESPACE)
    if not isinstance(namespace, str) or len(namespace) < 38 or namespace[-37] != ":":
        return None
    suffix = namespace[-36:]
    try:
        canonical = str(UUID(suffix))
    except ValueError:
        return None
    return canonical if canonical == suffix.lower() else None
