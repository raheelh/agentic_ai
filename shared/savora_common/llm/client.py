"""Shared Claude tool-calling agent loop used by every Savora agent service.

Kept deliberately framework-free (no LangGraph/LangChain hard dependency) so
the orchestration pattern is visible directly in the code: call the model,
execute whatever tools it asks for, feed the results back, repeat until it
stops asking for tools or a tool signals it needs a human.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import structlog
from anthropic import Anthropic, APIConnectionError, APIError, APIStatusError
from pydantic import BaseModel

from savora_common.config import Settings
from savora_common.config import settings as default_settings
from savora_common.models import ToolResult

logger = structlog.get_logger(__name__)

ToolHandler = Callable[[dict], Awaitable[ToolResult]]
FallbackFn = Callable[[list[dict], list["ToolSpec"]], Awaitable["AgentTurnResult"]]


@dataclass
class ToolSpec:
    """One tool a given agent can offer to Claude.

    `handler` is the actual Python coroutine invoked when Claude asks for the
    tool; guardrail checks live *inside* handlers (or are applied to their
    result), not here, so every entry point into a handler is protected the
    same way regardless of whether it was reached via the LLM loop or a
    direct HTTP call from another service.
    """

    name: str
    description: str
    input_schema: dict
    handler: ToolHandler

    def to_anthropic_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


class AgentTurnResult(BaseModel):
    reply_text: str
    tool_calls: list[dict] = []
    escalated: bool = False
    escalation_reason: str | None = None
    used_fallback: bool = False


class _CircuitBreaker:
    """Trips after consecutive provider failures; half-opens after a cooldown.

    Keeps a single flaky/slow LLM provider from cascading into every guest
    interaction timing out — once open, calls skip straight to the
    deterministic fallback until the cooldown elapses.
    """

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._consecutive_failures = 0
        self._opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        if time.monotonic() - self._opened_at > self.cooldown_seconds:
            return False  # half-open: let the next call through as a trial
        return True

    def record_success(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.failure_threshold:
            self._opened_at = time.monotonic()


class LLMClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or default_settings
        self._client: Anthropic | None = None
        if self.settings.anthropic_api_key:
            self._client = Anthropic(api_key=self.settings.anthropic_api_key)
        self._breaker = _CircuitBreaker()

    @property
    def is_live(self) -> bool:
        return self._client is not None and not self._breaker.is_open

    async def complete(
        self,
        *,
        system_prompt: str,
        user_message: str,
        fallback: Callable[[str], Awaitable[str]] | None = None,
        max_tokens: int = 256,
    ) -> str:
        """Single-turn, tool-free completion for small classification/
        extraction tasks (e.g. sentiment analysis) that don't need the full
        agent loop. Shares the same circuit breaker as run_agent_loop so a
        provider outage degrades both paths the same way.
        """
        if not self.is_live:
            return await fallback(user_message) if fallback is not None else ""

        try:
            response = await asyncio.to_thread(
                self._client.messages.create,
                model=self.settings.llm_model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=[{"role": "user", "content": user_message}],
            )
            self._breaker.record_success()
        except (APIConnectionError, APIStatusError, APIError) as exc:
            self._breaker.record_failure()
            logger.error("llm_complete_failed", error=str(exc))
            return await fallback(user_message) if fallback is not None else ""

        return "".join(block.text for block in response.content if block.type == "text")

    async def run_agent_loop(
        self,
        *,
        system_prompt: str,
        messages: list[dict],
        tools: list[ToolSpec],
        max_hops: int | None = None,
        fallback: FallbackFn | None = None,
    ) -> AgentTurnResult:
        """Drive the tool-calling loop to completion (final text answer),
        to a human hand-off, or to the hop limit.
        """
        max_hops = max_hops or self.settings.llm_max_tool_hops

        if not self.is_live:
            logger.warning("llm_fallback_engaged", reason="no_api_key_or_circuit_open")
            return await self._run_fallback(messages, tools, fallback)

        tool_calls_made: list[dict] = []
        working_messages = list(messages)
        tool_schemas = [t.to_anthropic_schema() for t in tools]
        tools_by_name = {t.name: t for t in tools}

        for hop in range(max_hops):
            try:
                response = await asyncio.to_thread(
                    self._client.messages.create,
                    model=self.settings.llm_model,
                    max_tokens=1024,
                    system=system_prompt,
                    messages=working_messages,
                    tools=tool_schemas,
                )
                self._breaker.record_success()
            except (APIConnectionError, APIStatusError, APIError) as exc:
                self._breaker.record_failure()
                logger.error("llm_call_failed", error=str(exc), hop=hop)
                return await self._run_fallback(working_messages, tools, fallback, tool_calls_made, str(exc))

            assistant_blocks = [block.model_dump() for block in response.content]
            working_messages.append({"role": "assistant", "content": assistant_blocks})

            if response.stop_reason != "tool_use":
                text = "".join(b.get("text", "") for b in assistant_blocks if b.get("type") == "text")
                return AgentTurnResult(reply_text=text, tool_calls=tool_calls_made)

            tool_result_blocks = []
            escalation: str | None = None
            for block in response.content:
                if block.type != "tool_use":
                    continue
                spec = tools_by_name.get(block.name)
                if spec is None:
                    tool_result = ToolResult(ok=False, data={"error": f"unknown tool {block.name}"})
                else:
                    tool_result = await spec.handler(block.input)
                tool_calls_made.append(
                    {"name": block.name, "input": block.input, "result": tool_result.model_dump()}
                )
                if tool_result.requires_human:
                    escalation = tool_result.human_reason or f"{block.name} requires human review"
                tool_result_blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": tool_result.model_dump_json(),
                        "is_error": not tool_result.ok,
                    }
                )

            if escalation:
                return AgentTurnResult(
                    reply_text="Let me get a team member to take care of this for you.",
                    tool_calls=tool_calls_made,
                    escalated=True,
                    escalation_reason=escalation,
                )

            working_messages.append({"role": "user", "content": tool_result_blocks})

        return AgentTurnResult(
            reply_text="This is taking longer than expected; a team member will follow up.",
            tool_calls=tool_calls_made,
            escalated=True,
            escalation_reason=f"Exceeded max tool hops ({max_hops}).",
        )

    async def _run_fallback(
        self,
        messages: list[dict],
        tools: list[ToolSpec],
        fallback: FallbackFn | None,
        tool_calls_made: list[dict] | None = None,
        error: str | None = None,
    ) -> AgentTurnResult:
        if fallback is not None:
            result = await fallback(messages, tools)
            result.used_fallback = True
            if tool_calls_made:
                result.tool_calls = tool_calls_made + result.tool_calls
            return result
        return AgentTurnResult(
            reply_text="I'm having trouble reaching my reasoning engine right now; a team member will follow up shortly.",
            tool_calls=tool_calls_made or [],
            escalated=True,
            escalation_reason=error or "LLM provider unavailable and no fallback configured.",
            used_fallback=True,
        )
