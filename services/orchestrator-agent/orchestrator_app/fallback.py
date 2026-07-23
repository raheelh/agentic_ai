"""Deterministic degraded-mode behavior used when Claude is unreachable (see
LLMClient's circuit breaker in savora_common.llm.client). The guest
experience should degrade to "simpler" rather than "broken": menu lookup and
escalation triage keep working without an LLM anywhere in the loop.
"""

from __future__ import annotations

from savora_common.llm.client import AgentTurnResult, ToolSpec

_ESCALATION_KEYWORDS = (
    "refund",
    "complaint",
    "cold food",
    "wrong order",
    "late delivery",
    "angry",
    "manager",
    "unacceptable",
)


async def rule_based_fallback(messages: list[dict], tools: list[ToolSpec]) -> AgentTurnResult:
    last_user_message = _last_user_text(messages)
    lowered = last_user_message.lower()
    tools_by_name = {t.name: t for t in tools}

    if any(kw in lowered for kw in _ESCALATION_KEYWORDS):
        return AgentTurnResult(
            reply_text=(
                "I'm sorry to hear that. I'm connecting you with a team member who can " "help right away."
            ),
            escalated=True,
            escalation_reason=(
                f"Fallback mode (LLM unavailable): message matched escalation keywords: "
                f"'{last_user_message[:200]}'"
            ),
        )

    if "menu" in lowered and "search_menu" in tools_by_name:
        result = await tools_by_name["search_menu"].handler({"query": last_user_message})
        if result.ok:
            items = result.data.get("items", [])
            names = ", ".join(i.get("name", "?") for i in items[:5]) or "nothing matching that right now"
            return AgentTurnResult(reply_text=f"Here's what we have: {names}.")

    return AgentTurnResult(
        reply_text=(
            "I'm running in a limited mode right now, but I can still look up the menu "
            "or connect you with a team member -- what would you like to do?"
        )
    )


def _last_user_text(messages: list[dict]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            content = message["content"]
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "".join(block.get("text", "") for block in content if isinstance(block, dict))
    return ""
