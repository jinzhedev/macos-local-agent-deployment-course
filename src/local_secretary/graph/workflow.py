from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt

from local_secretary.approvals import ApprovalService
from local_secretary.briefs import BriefBuilder
from local_secretary.contracts import ApprovalDecision
from local_secretary.db import Database
from local_secretary.memory import MemoryExtractor
from local_secretary.providers import Provider


class AssistantState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    run_id: str
    run_date: str
    query: str
    source_count: int
    memory_count: int
    brief: dict
    model: dict
    decision: dict
    result: dict


class LocalSecretaryGraph:
    def __init__(
        self,
        db: Database,
        output_dir: Path,
        provider: Provider | None = None,
        *,
        managed_checkpoint: bool = False,
    ):
        self.db = db
        self.provider = provider
        self._checkpoint_connection: sqlite3.Connection | None = None
        self.checkpointer: SqliteSaver | None = None
        if not managed_checkpoint:
            self._checkpoint_connection = sqlite3.connect(
                db.path, timeout=30, check_same_thread=False
            )
            self._checkpoint_connection.execute("PRAGMA journal_mode=WAL")
            self.checkpointer = SqliteSaver(self._checkpoint_connection)
        self.brief_builder = BriefBuilder(db, provider)
        self.memory_extractor = MemoryExtractor(db)
        self.approval_service = ApprovalService(db, output_dir)
        builder = StateGraph(AssistantState)
        if managed_checkpoint:
            builder.add_node("prepare_run", self.prepare_run_async)
            builder.add_node("collect_sources", self.collect_sources_async)
            builder.add_node("extract_work_items", self.extract_work_items_async)
            builder.add_node("draft_with_model", self.draft_with_model_async)
            builder.add_node("request_approval", self.request_approval_async)
            builder.add_node("apply_decision", self.apply_decision_async)
        else:
            builder.add_node("prepare_run", self.prepare_run)
            builder.add_node("collect_sources", self.collect_sources)
            builder.add_node("extract_work_items", self.extract_work_items)
            builder.add_node("draft_with_model", self.draft_with_model)
            builder.add_node("request_approval", self.request_approval)
            builder.add_node("apply_decision", self.apply_decision)
        builder.add_edge(START, "prepare_run")
        builder.add_edge("prepare_run", "collect_sources")
        builder.add_edge("collect_sources", "extract_work_items")
        builder.add_edge("extract_work_items", "draft_with_model")
        builder.add_edge("draft_with_model", "request_approval")
        builder.add_edge("request_approval", "apply_decision")
        builder.add_edge("apply_decision", END)
        self.graph = (
            builder.compile()
            if managed_checkpoint
            else builder.compile(checkpointer=self.checkpointer)
        )

    def prepare_run(self, state: AssistantState, config: RunnableConfig) -> dict[str, Any]:
        if state.get("run_id") and state.get("run_date") and state.get("query"):
            return {}
        query = state.get("query") or _latest_user_text(state.get("messages", []))
        if not query:
            raise ValueError("query or a human message is required")
        run_date = state.get("run_date") or date.today().isoformat()
        existing = self.db.one(
            """
            SELECT * FROM runs
            WHERE run_date=? AND status IN ('running', 'waiting_approval', 'completed')
            ORDER BY created_at DESC LIMIT 1
            """,
            (run_date,),
        )
        if existing:
            return {
                "run_id": existing["run_id"],
                "run_date": existing["run_date"],
                "query": query,
            }
        run_id = f"run_{uuid.uuid4().hex}"
        thread_id = str(config.get("configurable", {}).get("thread_id") or run_id)
        now = datetime.now(UTC).isoformat()
        self.db.execute(
            "INSERT INTO runs VALUES(?, ?, ?, 'running', NULL, NULL, NULL, ?, ?)",
            (run_id, thread_id, run_date, now, now),
        )
        return {"run_id": run_id, "run_date": run_date, "query": query}

    def collect_sources(self, state: AssistantState) -> dict:
        del state
        count = self.db.scalar("SELECT COUNT(*) FROM documents WHERE status='current'") or 0
        return {"source_count": count}

    def extract_work_items(self, state: AssistantState) -> dict:
        del state
        memories = self.memory_extractor.extract_all()
        return {"memory_count": len(memories)}

    def draft_with_model(self, state: AssistantState) -> dict:
        brief = self.brief_builder.build(date.fromisoformat(state["run_date"]), state["query"])
        self.db.execute(
            "UPDATE runs SET brief_id=?, updated_at=datetime('now') WHERE run_id=?",
            (brief.brief_id, state["run_id"]),
        )
        model = (
            {
                "provider": self.provider.kind.value,
                "name": self.provider.model,
            }
            if self.provider is not None
            else {"provider": "deterministic", "name": "none"}
        )
        return {"brief": brief.model_dump(mode="json"), "model": model}

    # Keep the Python method name usable by existing integrations while the graph exposes
    # the model boundary explicitly as ``draft_with_model``.
    def draft_brief(self, state: AssistantState) -> dict:
        return self.draft_with_model(state)

    def request_approval(self, state: AssistantState) -> dict:
        response = interrupt(
            [
                {
                    "action_request": {
                        "action": "review_brief",
                        "args": {
                            "run_id": state["run_id"],
                            "brief_json": json.dumps(state["brief"], ensure_ascii=False),
                            "selected_item_ids": [],
                            "comment": "",
                        },
                    },
                    "config": {
                        "allow_ignore": True,
                        "allow_respond": False,
                        "allow_edit": True,
                        "allow_accept": True,
                    },
                    "description": (
                        "检查简报及来源；可填写 selected_item_ids（JSON 数组或逗号分隔），"
                        "再接受、忽略，或编辑 brief_json 后提交。"
                    ),
                }
            ]
        )
        return {"decision": _approval_decision(state["run_id"], response)}

    def apply_decision(self, state: AssistantState) -> dict:
        decision = ApprovalDecision.model_validate(state["decision"])
        result = self.approval_service.submit(state["run_id"], decision)
        update: dict[str, Any] = {"result": result}
        if decision.edited_brief is not None:
            update["brief"] = decision.edited_brief.model_dump(mode="json")
        if state.get("messages") is not None:
            update["messages"] = [
                AIMessage(
                    content=(
                        f"简报已{_decision_label(decision.decision)}。"
                        f"运行状态：{result['status']}。"
                    )
                )
            ]
        return update

    async def prepare_run_async(
        self, state: AssistantState, config: RunnableConfig
    ) -> dict[str, Any]:
        return await asyncio.to_thread(self.prepare_run, state, config)

    async def collect_sources_async(self, state: AssistantState) -> dict:
        return await asyncio.to_thread(self.collect_sources, state)

    async def extract_work_items_async(self, state: AssistantState) -> dict:
        return await asyncio.to_thread(self.extract_work_items, state)

    async def draft_with_model_async(self, state: AssistantState) -> dict:
        return await asyncio.to_thread(self.draft_with_model, state)

    async def draft_brief_async(self, state: AssistantState) -> dict:
        return await self.draft_with_model_async(state)

    async def request_approval_async(self, state: AssistantState) -> dict:
        return self.request_approval(state)

    async def apply_decision_async(self, state: AssistantState) -> dict:
        return await asyncio.to_thread(self.apply_decision, state)

    def close(self) -> None:
        if self._checkpoint_connection is not None:
            self._checkpoint_connection.close()


def _latest_user_text(messages: list[AnyMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return str(message.content).strip()
    return ""


def _approval_decision(run_id: str, response: object) -> dict[str, object]:
    if isinstance(response, dict) and response.get("decision") in {
        "approve",
        "edit",
        "reject",
    }:
        result = dict(response)
        result["selected_item_ids"] = _selected_item_ids(
            response.get("selected_item_ids")
        )
        return result
    item = response[0] if isinstance(response, list) and response else response
    if not isinstance(item, dict):
        raise ValueError("unsupported human response")
    response_type = str(item.get("type", ""))
    decision = {"accept": "approve", "edit": "edit", "ignore": "reject"}.get(response_type)
    if decision is None:
        raise ValueError(f"unsupported human response type: {response_type}")
    response_args = item.get("args")
    action_args = (
        response_args.get("args", {})
        if isinstance(response_args, dict) and "action" in response_args
        else response_args
    )
    comment = action_args.get("comment", "") if isinstance(action_args, dict) else ""
    result: dict[str, object] = {
        "decision": decision,
        "comment": comment,
        "selected_item_ids": _selected_item_ids(
            action_args.get("selected_item_ids")
            if isinstance(action_args, dict)
            else None
        ),
        "idempotency_key": f"inbox-{run_id}-{response_type}",
    }
    if response_type == "edit":
        if not isinstance(action_args, dict):
            raise ValueError("edit response requires action args")
        brief_json = action_args.get("brief_json")
        if not isinstance(brief_json, str):
            raise ValueError("edit response requires brief_json")
        result["edited_brief"] = json.loads(brief_json)
    return result


def _selected_item_ids(value: object) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                value = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError("selected_item_ids is not valid JSON") from exc
        else:
            value = stripped.replace("\n", ",").split(",")
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("selected_item_ids must be a string list")
    result: list[str] = []
    for item in value:
        item_id = item.strip()
        if item_id and item_id not in result:
            result.append(item_id)
    return result


def _decision_label(decision: str) -> str:
    return {"approve": "批准", "edit": "修改", "reject": "拒绝"}[decision]
