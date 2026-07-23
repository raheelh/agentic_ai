"""Public-facing routes: the only ones third-party channels (web, kiosk,
chat, voice, POS) ever call directly. Everything here either forwards to the
Orchestrator (conversational turns) or publishes an event for an
out-of-band, no-live-conversation path (post-order feedback).
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from savora_common.events.schemas import FeedbackReceived
from savora_common.observability.tracing import current_trace_id

logger = structlog.get_logger(__name__)
router = APIRouter()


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
async def turns(payload: TurnRequest, request: Request) -> TurnResponse:
    orchestrator = request.app.state.orchestrator_client
    try:
        response = await orchestrator.post_tool(
            "/v1/turns", payload.model_dump(), trace_id=current_trace_id()
        )
    except Exception as exc:
        logger.exception("orchestrator_unreachable", session_id=payload.session_id)
        raise HTTPException(status_code=503, detail="orchestrator temporarily unavailable") from exc
    return TurnResponse(**response)


class FeedbackRequest(BaseModel):
    store_id: str
    channel: str
    text: str
    order_id: str | None = None
    customer_id: str | None = None


class FeedbackResponse(BaseModel):
    accepted: bool = True


@router.post("/v1/feedback", response_model=FeedbackResponse)
async def feedback(payload: FeedbackRequest, request: Request) -> FeedbackResponse:
    event_bus = request.app.state.event_bus
    await event_bus.publish(
        "feedback.events",
        FeedbackReceived(
            store_id=payload.store_id,
            order_id=payload.order_id,
            customer_id=payload.customer_id,
            channel=payload.channel,
            raw_text=payload.text,
            trace_id=current_trace_id(),
        ),
    )
    return FeedbackResponse(accepted=True)
