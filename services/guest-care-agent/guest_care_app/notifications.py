"""Slack notification for the human-in-the-loop hand-off. Best-effort: a
failed Slack post never blocks or fails the guardrail decision that
triggered it -- the escalation row in Postgres is the source of truth,
Slack is just the paging mechanism on top of it.
"""

from __future__ import annotations

import httpx
import structlog

logger = structlog.get_logger(__name__)


async def send_slack_notification(webhook_url: str, message: str) -> bool:
    if not webhook_url:
        return False
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.post(webhook_url, json={"text": message})
            response.raise_for_status()
        return True
    except Exception:
        logger.warning("slack_notification_failed", message=message)
        return False
