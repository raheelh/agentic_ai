import pytest
from gc_fakes import InMemoryGuestCareRepository
from guest_care_app.tools import build_tool_registry
from savora_common.config import Settings
from savora_common.guardrails.policy import GuardrailEngine
from savora_common.llm.client import LLMClient


def make_registry(repo=None, settings=None):
    repo = repo or InMemoryGuestCareRepository()
    settings = settings or Settings(anthropic_api_key="", slack_webhook_url="")
    llm_client = LLMClient(settings)
    guardrails = GuardrailEngine(settings)
    return build_tool_registry(repo, llm_client, guardrails, settings), repo


@pytest.mark.asyncio
async def test_issue_refund_within_policy_is_auto_approved():
    registry, repo = make_registry()
    repo.seed_order("order-1", total=50.0, customer_id="cust-1")

    result = await registry.get("issue_refund").handler(
        {"order_id": "order-1", "amount": 15.0, "reason": "food arrived cold"}
    )
    assert result.ok
    assert not result.requires_human
    assert len(repo.refunds) == 1


@pytest.mark.asyncio
async def test_issue_refund_above_ceiling_escalates_and_creates_escalation_record():
    registry, repo = make_registry()
    repo.seed_order("order-2", total=200.0, customer_id="cust-2")

    result = await registry.get("issue_refund").handler(
        {"order_id": "order-2", "amount": 100.0, "reason": "order was very late"}
    )
    assert not result.ok
    assert result.requires_human
    assert len(repo.escalations) == 1
    assert repo.refunds == []


@pytest.mark.asyncio
async def test_issue_refund_with_safety_keyword_always_escalates():
    registry, repo = make_registry()
    repo.seed_order("order-3", total=30.0, customer_id="cust-3")

    result = await registry.get("issue_refund").handler(
        {"order_id": "order-3", "amount": 5.0, "reason": "I found glass in my food"}
    )
    assert not result.ok
    assert result.requires_human
    assert len(repo.escalations) == 1


@pytest.mark.asyncio
async def test_issue_refund_unknown_order():
    registry, repo = make_registry()
    result = await registry.get("issue_refund").handler(
        {"order_id": "does-not-exist", "amount": 5.0, "reason": "wrong item"}
    )
    assert not result.ok
    assert "not found" in result.data["error"]


@pytest.mark.asyncio
async def test_repeat_refund_pattern_escalates():
    registry, repo = make_registry()
    repo.seed_order("order-4", total=50.0, customer_id="cust-4")
    for _ in range(2):
        await repo.create_refund(
            order_id="order-4", amount=10.0, reason="prior issue", decided_by="agent:guest-care"
        )

    result = await registry.get("issue_refund").handler(
        {"order_id": "order-4", "amount": 10.0, "reason": "another small issue"}
    )
    assert not result.ok
    assert result.requires_human


@pytest.mark.asyncio
async def test_create_escalation_tool_creates_record():
    registry, repo = make_registry()
    result = await registry.get("create_escalation").handler(
        {"order_id": "order-5", "store_id": "store-1", "customer_id": "cust-5", "reason": "guest very upset"}
    )
    assert result.ok
    assert len(repo.escalations) == 1
    assert result.data["status"] == "open"


@pytest.mark.asyncio
async def test_analyze_sentiment_tool_returns_category():
    registry, _ = make_registry()
    result = await registry.get("analyze_sentiment").handler({"text": "This was absolutely wonderful!"})
    assert result.ok
    assert result.data["category"] == "compliment"


@pytest.mark.asyncio
async def test_notify_slack_without_webhook_configured_is_noop_ok():
    registry, _ = make_registry()
    result = await registry.get("notify_slack").handler({"message": "hello ops"})
    assert result.ok
    assert result.data["sent"] is False
