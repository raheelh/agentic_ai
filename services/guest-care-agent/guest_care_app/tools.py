"""Tool implementations exposed by the Guest Care Agent: sentiment analysis,
guardrail-checked refunds, escalation creation, and Slack paging. This is the
strictest guardrail surface in the fleet -- refunds and safety issues are the
two things this system will not let an LLM decide alone (see
docs/AGENTS.md and savora_common.guardrails.policy).
"""

from __future__ import annotations

from savora_common.config import Settings
from savora_common.config import settings as default_settings
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.http.tool_registry import ToolRegistry
from savora_common.llm.client import LLMClient
from savora_common.models import ToolResult

from guest_care_app.notifications import send_slack_notification
from guest_care_app.repository import GuestCareRepository
from guest_care_app.sentiment import analyze_sentiment


def build_tool_registry(
    repo: GuestCareRepository,
    llm_client: LLMClient,
    guardrails: GuardrailEngine | None = None,
    settings: Settings | None = None,
) -> ToolRegistry:
    guardrails = guardrails or GuardrailEngine()
    settings = settings or default_settings
    registry = ToolRegistry()

    @registry.register(
        name="analyze_sentiment",
        description="Analyze the sentiment and category (compliment/complaint/neutral/safety) of guest feedback text.",
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    )
    async def analyze_sentiment_tool(payload: dict) -> ToolResult:
        result = await analyze_sentiment(llm_client, payload["text"])
        return ToolResult(ok=True, data=result)

    @registry.register(
        name="issue_refund",
        description=(
            "Issue a refund for an order. Subject to a strict guardrail: refunds above "
            "policy ceiling, exceeding the order total, matching a repeat-refund "
            "pattern, or where the complaint mentions a safety issue are always "
            "escalated to a human, never auto-approved."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "amount": {"type": "number"},
                "reason": {"type": "string"},
                "customer_id": {"type": "string"},
            },
            "required": ["order_id", "amount", "reason"],
        },
    )
    async def issue_refund(payload: dict) -> ToolResult:
        return await _issue_refund(payload, repo, guardrails, settings)

    @registry.register(
        name="create_escalation",
        description="Create a human-in-the-loop escalation and page the on-call team.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "store_id": {"type": "string"},
                "customer_id": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["reason"],
        },
    )
    async def create_escalation(payload: dict) -> ToolResult:
        escalation_id = await repo.create_escalation(
            order_id=payload.get("order_id"),
            store_id=payload.get("store_id"),
            customer_id=payload.get("customer_id"),
            reason=payload["reason"],
        )
        await send_slack_notification(
            settings.slack_webhook_url,
            f":rotating_light: New Savora escalation `{escalation_id}`: {payload['reason']}",
        )
        return ToolResult(ok=True, data={"escalation_id": escalation_id, "status": "open"})

    @registry.register(
        name="notify_slack",
        description="Post a message to the ops Slack channel.",
        input_schema={
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
        },
    )
    async def notify_slack(payload: dict) -> ToolResult:
        sent = await send_slack_notification(settings.slack_webhook_url, payload["message"])
        return ToolResult(ok=True, data={"sent": sent})

    return registry


async def _issue_refund(
    payload: dict, repo: GuestCareRepository, guardrails: GuardrailEngine, settings: Settings
) -> ToolResult:
    order_id = payload["order_id"]
    amount = float(payload["amount"])
    reason = payload["reason"]

    order_total = await repo.get_order_total(order_id)
    if order_total is None:
        return ToolResult(ok=False, data={"error": f"order {order_id} not found"})

    customer_id = payload.get("customer_id") or await repo.get_customer_id_for_order(order_id)
    prior_refund_count = 0
    if customer_id:
        prior_refund_count = await repo.count_recent_refunds(
            customer_id, settings.repeat_refund_lookback_days
        )

    decision = guardrails.check_refund(
        amount=amount,
        order_total=order_total,
        complaint_text=reason,
        prior_refund_count_in_window=prior_refund_count,
    )

    if not decision.allowed:
        escalation_id = await repo.create_escalation(
            order_id=order_id,
            store_id=None,
            customer_id=customer_id,
            reason=f"Refund request needs human review: {decision.reason} (requested ${amount:.2f} for '{reason}')",
        )
        await send_slack_notification(
            settings.slack_webhook_url,
            f":rotating_light: Refund needs approval (order {order_id}, ${amount:.2f}): {decision.reason}",
        )
        return ToolResult(
            ok=False,
            requires_human=True,
            human_reason=decision.reason,
            data={"escalation_id": escalation_id},
        )

    refund_id = await repo.create_refund(
        order_id=order_id, amount=amount, reason=reason, decided_by="agent:guest-care"
    )
    return ToolResult(ok=True, data={"refund_id": refund_id, "amount": amount, "status": "issued"})
