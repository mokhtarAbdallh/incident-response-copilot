"""Shared A2A plumbing for our agents (a2a-sdk 1.x, A2A protocol 1.0).

Docs used: a2a-protocol.org/latest/specification, the Python tutorials (pages 3-6), the
v0.3 -> v1.0 migration guide in github.com/a2aproject/a2a-python, and the helloworld sample
in github.com/a2aproject/a2a-samples. Signatures verified in the installed package.

Server side, per agent:
- AgentCard: who I am, where I live, which skills I offer. Served at
  /.well-known/agent-card.json so clients can DISCOVER the agent before calling it.
- AgentExecutor: my logic. It never answers directly; it publishes events (Task, status
  updates, artifacts) onto an EventQueue and the SDK turns them into protocol responses.
- DefaultRequestHandler + InMemoryTaskStore: the SDK keeps task state between messages
  (needed for multi-turn, e.g. waiting for a human approval).

Payloads are JSON in DataParts, validated with our Pydantic models (irc.common.models).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import (
    get_data_parts,
    new_data_part,
    new_message,
    new_task_from_user_message,
    new_text_message,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    Role,
    SendMessageRequest,
    Task,
    TaskState,
)
from pydantic import BaseModel, ValidationError
from starlette.applications import Starlette

log = logging.getLogger(__name__)
JSON = "application/json"


# ---------------------------------------------------------------- server side


def agent_card(name: str, description: str, url: str, skills: list[AgentSkill]) -> AgentCard:
    return AgentCard(
        name=name,
        description=description,
        version="0.1.0",
        supported_interfaces=[
            AgentInterface(protocol_binding="JSONRPC", url=url, protocol_version="1.0")
        ],
        capabilities=AgentCapabilities(streaming=True),
        default_input_modes=[JSON],
        default_output_modes=[JSON],
        skills=skills,
    )


def build_app(
    card: AgentCard,
    executor: AgentExecutor,
    lifespan: Callable[[Starlette], AbstractAsyncContextManager[None]] | None = None,
) -> Starlette:
    handler = DefaultRequestHandler(
        agent_executor=executor, task_store=InMemoryTaskStore(), agent_card=card
    )
    routes = [*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")]
    return Starlette(routes=routes, lifespan=lifespan)


class BadInput(Exception):
    """Raised by a handler when the request is invalid: the task is REJECTED, not FAILED."""


class JsonExecutor(AgentExecutor):
    """Base executor: JSON in, JSON artifact out, with the task lifecycle handled here.

    Lifecycle we publish: SUBMITTED (new task) -> WORKING -> COMPLETED with a "result"
    artifact, or REJECTED (bad input), FAILED (our bug / dependency down), or
    INPUT_REQUIRED (handler asked a human something; the task stays open).
    Subclasses implement `handle(data, task, updater)`.
    """

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task = context.current_task
        if task is None:
            task = new_task_from_user_message(context.message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        parts = get_data_parts(context.message.parts)
        await updater.start_work()
        try:
            if len(parts) != 1 or not isinstance(parts[0], dict):
                raise BadInput("expected exactly one JSON object (DataPart)")
            await self.handle(parts[0], task, updater)
        except (BadInput, ValidationError) as exc:
            await updater.reject(self._text(updater, f"rejected: {_short(exc)}"))
        except Exception as exc:  # noqa: BLE001 - report as FAILED instead of a 500
            log.exception("%s failed", type(self).__name__)
            await updater.failed(self._text(updater, f"failed: {type(exc).__name__}: {exc}"))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        task = context.current_task
        if task is not None:
            await TaskUpdater(event_queue, task.id, task.context_id).cancel()

    async def handle(self, data: dict[str, Any], task: Task, updater: TaskUpdater) -> None:
        raise NotImplementedError

    # helpers for subclasses
    @staticmethod
    def _text(updater: TaskUpdater, text: str):
        return new_text_message(text, task_id=updater.task_id, context_id=updater.context_id)

    @staticmethod
    async def progress(updater: TaskUpdater, text: str) -> None:
        """A WORKING status update with a human-readable note (visible when streaming)."""
        await updater.update_status(TaskState.TASK_STATE_WORKING, JsonExecutor._text(updater, text))

    @staticmethod
    async def finish(updater: TaskUpdater, result: BaseModel) -> None:
        await updater.add_artifact([new_data_part(result.model_dump(mode="json"))], name="result")
        await updater.complete()


def _short(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:3])
    return str(exc)


# ---------------------------------------------------------------- client side


class AgentError(RuntimeError):
    def __init__(self, agent: str, task: Task, text: str) -> None:
        super().__init__(f"{agent}: task {TaskState.Name(task.status.state)}: {text}")
        self.task = task


class AgentClient:
    """Thin A2A client: discover the card, send one JSON message, get the final Task back.

    Non-streaming send: the server holds the request until the task is terminal or
    interrupted (INPUT_REQUIRED), then returns the Task. The SDK adds `A2A-Version: 1.0`.
    """

    def __init__(self, base_url: str, http: httpx.AsyncClient) -> None:
        self.base_url, self.http = base_url, http
        self.card: AgentCard | None = None
        self._client = None

    async def connect(self) -> AgentCard:
        self.card = await A2ACardResolver(
            httpx_client=self.http, base_url=self.base_url
        ).get_agent_card()
        config = ClientConfig(streaming=False, httpx_client=self.http)
        self._client = await create_client(self.card, client_config=config)
        return self.card

    async def send(
        self, data: dict[str, Any], task_id: str | None = None, context_id: str | None = None
    ) -> Task:
        if self._client is None:
            await self.connect()
        message = new_message(
            [new_data_part(data)], task_id=task_id, context_id=context_id, role=Role.ROLE_USER
        )
        last: Task | None = None
        async for chunk in self._client.send_message(SendMessageRequest(message=message)):
            if chunk.HasField("task"):
                last = chunk.task
        if last is None:
            raise RuntimeError(f"{self.base_url}: no Task in response")
        return last

    async def call(self, data: dict[str, Any], result: type[BaseModel], **ids: str) -> BaseModel:
        """Send and require COMPLETED; parse the "result" artifact into `result`."""
        task = await self.send(data, **ids)
        if task.status.state != TaskState.TASK_STATE_COMPLETED:
            raise AgentError(
                self.card.name if self.card else self.base_url, task, status_text(task)
            )
        return result.model_validate(result_data(task))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()


def result_data(task: Task, name: str = "result") -> dict[str, Any]:
    for artifact in task.artifacts:
        if artifact.name == name:
            return get_data_parts(artifact.parts)[0]
    raise KeyError(f"task has no {name!r} artifact")


def status_text(task: Task) -> str:
    if not task.status.HasField("message"):
        return ""
    return " ".join(p.text for p in task.status.message.parts if p.HasField("text"))
