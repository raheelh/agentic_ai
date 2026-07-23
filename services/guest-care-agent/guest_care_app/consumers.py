"""Reacts to `feedback.received` (posted by the API Gateway or Guest
Experience Agent for out-of-band channels like a post-order survey, where
there's no live conversation for the Orchestrator to route). Every message
gets scored and recorded; anything scored "safety" is escalated immediately
rather than waiting for a human to notice it in a dashboard.
"""

from __future__ import annotations

import structlog
from savora_common.config import Settings
from savora_common.llm.client import LLMClient

from guest_care_app.notifications import send_slack_notification
from guest_care_app.repository import GuestCareRepository
from guest_care_app.sentiment import analyze_sentiment

logger = structlog.get_logger(__name__)


def build_feedback_received_handler(repo: GuestCareRepository, llm_client: LLMClient, settings: Settings):
    async def handle(payload: dict) -> None:
        sentiment = await analyze_sentiment(llm_client, payload["raw_text"])

        await repo.create_feedback_record(
            order_id=payload.get("order_id"),
            channel=payload["channel"],
            raw_text=payload["raw_text"],
            sentiment_score=sentiment["sentiment_score"],
            category=sentiment["category"],
        )

        if sentiment["category"] == "safety":
            escalation_id = await repo.create_escalation(
                order_id=payload.get("order_id"),
                store_id=payload.get("store_id"),
                customer_id=payload.get("customer_id"),
                reason=f"Safety-flagged feedback (order {payload.get('order_id')}): {payload['raw_text'][:300]}",
            )
            await send_slack_notification(
                settings.slack_webhook_url,
                f":rotating_light: SAFETY feedback escalated `{escalation_id}` on order {payload.get('order_id')}",
            )
            logger.warning("safety_feedback_escalated", escalation_id=escalation_id)
        else:
            logger.info(
                "feedback_recorded",
                category=sentiment["category"],
                sentiment_score=sentiment["sentiment_score"],
            )

    return handle
