import pytest
from gc_fakes import InMemoryGuestCareRepository
from guest_care_app.consumers import build_feedback_received_handler
from savora_common.config import Settings
from savora_common.llm.client import LLMClient


@pytest.mark.asyncio
async def test_ordinary_negative_feedback_is_recorded_but_not_escalated():
    repo = InMemoryGuestCareRepository()
    settings = Settings(anthropic_api_key="", slack_webhook_url="")
    handler = build_feedback_received_handler(repo, LLMClient(settings), settings)

    await handler({"order_id": "order-1", "channel": "web", "raw_text": "The food was cold and late"})

    assert len(repo.feedback) == 1
    assert repo.feedback[0]["category"] == "complaint"
    assert repo.escalations == []


@pytest.mark.asyncio
async def test_safety_feedback_is_recorded_and_escalated():
    repo = InMemoryGuestCareRepository()
    settings = Settings(anthropic_api_key="", slack_webhook_url="")
    handler = build_feedback_received_handler(repo, LLMClient(settings), settings)

    await handler(
        {
            "order_id": "order-2",
            "store_id": "store-1",
            "customer_id": "cust-1",
            "channel": "web",
            "raw_text": "I had an allergic reaction after eating this dish",
        }
    )

    assert len(repo.feedback) == 1
    assert repo.feedback[0]["category"] == "safety"
    assert len(repo.escalations) == 1
    assert repo.escalations[0]["order_id"] == "order-2"
