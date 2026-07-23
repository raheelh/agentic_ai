from __future__ import annotations

import structlog
from fastapi import APIRouter, Request
from pydantic import BaseModel
from savora_common.llm.client import AgentTurnResult, LLMClient
from savora_common.observability.tracing import current_trace_id

from orchestrator_app.fallback import rule_based_fallback
from orchestrator_app.session_store import SessionState

logger = structlog.get_logger(__name__)
router = APIRouter()

SYSTEM_PROMPT = """You are Savora, the concierge agent for a multi-location restaurant chain.

You can help guests order food, book reservations, answer menu questions, and
resolve issues with a past order. You have tools to search the menu, place
orders, make reservations, check active promotions, and escalate to a human
team member when something is outside your authority.

Rules:
- Never invent menu items, prices, or allergen information -- always use
  search_menu / get_item_detail rather than guessing.
- If a guest's order contains an ingredient on their allergy profile, you
  must get their explicit confirmation before placing the order.
- If a tool result indicates it requires human review, stop and tell the
  guest a team member will follow up -- do not try to talk them out of it or
  route around it.
- Keep replies short and concrete: what you did, what it costs, and what
  happens next.
"""

_llm_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client


class TurnRequest(BaseModel):
    session_id: str
    channel: str
    message: str
    store_id: str | None = None
    customer_id: str | None = None


class TurnResponse(BaseModel):
    reply: str
    escalated: bool = False
    escalation_reason: str | None = None
    used_fallback: bool = False


@router.post("/v1/turns", response_model=TurnResponse)
async def handle_turn(payload: TurnRequest, request: Request) -> TurnResponse:
    session_store = request.app.state.session_store
    tools = request.app.state.tools

    state: SessionState = await session_store.load(payload.session_id, payload.channel, payload.store_id)
    if payload.store_id:
        state.store_id = payload.store_id
    if payload.customer_id:
        state.customer_id = payload.customer_id
    state.append("user", payload.message)

    llm = get_llm_client()
    result: AgentTurnResult = await llm.run_agent_loop(
        system_prompt=_render_system_prompt(state),
        messages=state.as_messages(),
        tools=tools,
        fallback=rule_based_fallback,
    )

    if result.escalated:
        await _raise_escalation(request, state, result.escalation_reason or "unspecified")

    state.append("assistant", result.reply_text)
    await session_store.save(state)

    logger.info(
        "turn_handled",
        session_id=payload.session_id,
        escalated=result.escalated,
        used_fallback=result.used_fallback,
        tool_call_count=len(result.tool_calls),
        trace_id=current_trace_id(),
    )

    return TurnResponse(
        reply=result.reply_text,
        escalated=result.escalated,
        escalation_reason=result.escalation_reason,
        used_fallback=result.used_fallback,
    )


def _render_system_prompt(state: SessionState) -> str:
    context = f"store_id={state.store_id or 'unknown'}, customer_id={state.customer_id or 'anonymous'}"
    return f"{SYSTEM_PROMPT}\nSession context: {context}"


async def _raise_escalation(request: Request, state: SessionState, reason: str) -> None:
    guest_care = request.app.state.clients.get("guest-care")
    if guest_care is None:
        return
    try:
        await guest_care.post_tool(
            "/tools/create_escalation",
            {
                "order_id": None,
                "reason": reason,
                "store_id": state.store_id,
                "customer_id": state.customer_id,
            },
        )
    except Exception:
        logger.exception("escalation_creation_failed", session_id=state.session_id)
