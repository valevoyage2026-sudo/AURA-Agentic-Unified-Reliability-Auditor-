"""
Orchestrator graph interface with LangGraph Postgres checkpointing,
rollback, and mid-pipeline recovery (DEV1-R4, AGENTS.md §1).
"""

import logging
from typing import Any, Dict, List, Optional, Union

from langgraph.checkpoint.memory import MemorySaver

from app.core.config import settings
from app.graph.workflow import (
    NODE_TO_STAGE,
    app_graph,
    build_aura_graph,
    evaluate_node,
    generate_candidate_node,
    plan_node,
    repair_node,
    response_node,
    retrieve_node,
    short_circuit_node,
    stream_aura_events,
    verify_node,
    workflow,
)
from app.schemas.schemas import AuraState

logger = logging.getLogger(__name__)


def create_postgres_checkpointer(db_url: Optional[str] = None) -> Any:
    """
    Create a LangGraph PostgresSaver checkpointer using settings.DATABASE_URL.
    Falls back cleanly to MemorySaver when langgraph-checkpoint-postgres or
    a live Postgres instance is unavailable.
    """
    target_url = db_url or settings.DATABASE_URL
    try:
        from langgraph.checkpoint.postgres import PostgresSaver  # type: ignore

        saver = PostgresSaver.from_conn_string(target_url)
        if hasattr(saver, "setup"):
            saver.setup()
        return saver
    except ImportError:
        logger.warning(
            "langgraph-checkpoint-postgres not installed; using in-memory checkpoint fallback."
        )
    except Exception as exc:
        logger.warning(
            f"Postgres checkpointer unavailable ({type(exc).__name__}); using in-memory fallback."
        )
    return MemorySaver()


def build_checkpointed_graph(
    checkpointer: Optional[Any] = None,
    db_url: Optional[str] = None,
) -> Any:
    """Compile the AURA workflow StateGraph with a persistent checkpointer."""
    saver = checkpointer if checkpointer is not None else create_postgres_checkpointer(db_url=db_url)
    return workflow.compile(checkpointer=saver)


def _checkpoint_config(thread_id: str, checkpoint_id: Optional[str] = None) -> Dict[str, Any]:
    configurable: Dict[str, Any] = {"thread_id": thread_id}
    if checkpoint_id:
        configurable["checkpoint_id"] = checkpoint_id
    return {"configurable": configurable}


def invoke_with_recovery(
    initial_state: Optional[Union[AuraState, Dict[str, Any]]],
    thread_id: str,
    graph: Optional[Any] = None,
    checkpoint_id: Optional[str] = None,
) -> Any:
    """
    Execute or resume a checkpointed AURA workflow run for `thread_id`.
    Pass `initial_state=None` to resume from the last persisted node transition
    (or from a specific `checkpoint_id` for rollback).
    """
    target_graph = graph if graph is not None else build_checkpointed_graph()
    config = _checkpoint_config(thread_id=thread_id, checkpoint_id=checkpoint_id)
    return target_graph.invoke(initial_state, config=config)


def resume_from_checkpoint(
    thread_id: str,
    graph: Any,
    checkpoint_id: Optional[str] = None,
) -> Any:
    """Resume an interrupted run from its last persisted node transition or rollback checkpoint."""
    return invoke_with_recovery(
        initial_state=None,
        thread_id=thread_id,
        graph=graph,
        checkpoint_id=checkpoint_id,
    )


def get_checkpoint_history(thread_id: str, graph: Any) -> List[Dict[str, Any]]:
    """Return ordered checkpoint metadata snapshots for a workflow thread."""
    config = _checkpoint_config(thread_id=thread_id)
    history: List[Dict[str, Any]] = []
    for snapshot in graph.get_state_history(config):
        meta = getattr(snapshot, "metadata", {}) or {}
        snap_cfg = getattr(snapshot, "config", {}).get("configurable", {})
        history.append(
            {
                "checkpoint_id": snap_cfg.get("checkpoint_id"),
                "next": list(getattr(snapshot, "next", ()) or ()),
                "step": meta.get("step"),
                "source": meta.get("source"),
            }
        )
    return history


__all__ = [
    "app_graph",
    "build_aura_graph",
    "build_checkpointed_graph",
    "create_postgres_checkpointer",
    "invoke_with_recovery",
    "resume_from_checkpoint",
    "get_checkpoint_history",
    "stream_aura_events",
    "NODE_TO_STAGE",
    "plan_node",
    "retrieve_node",
    "short_circuit_node",
    "verify_node",
    "evaluate_node",
    "repair_node",
    "response_node",
    "generate_candidate_node",
]
