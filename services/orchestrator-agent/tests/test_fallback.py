import pytest
from orchestrator_app.fallback import rule_based_fallback
from savora_common.llm.client import ToolSpec
from savora_common.models import ToolResult


@pytest.mark.asyncio
async def test_escalation_keyword_triggers_human_handoff():
    result = await rule_based_fallback(
        messages=[{"role": "user", "content": "This is unacceptable, I want a refund"}],
        tools=[],
    )
    assert result.escalated
    assert "team member" in result.reply_text.lower()


@pytest.mark.asyncio
async def test_menu_keyword_calls_search_menu_tool():
    async def handler(_input: dict) -> ToolResult:
        return ToolResult(ok=True, data={"items": [{"name": "Margherita Pizza"}, {"name": "Pad Thai"}]})

    search_menu = ToolSpec(name="search_menu", description="", input_schema={}, handler=handler)

    result = await rule_based_fallback(
        messages=[{"role": "user", "content": "what's on the menu?"}],
        tools=[search_menu],
    )
    assert not result.escalated
    assert "Margherita Pizza" in result.reply_text
    assert "Pad Thai" in result.reply_text


@pytest.mark.asyncio
async def test_generic_message_without_matching_tool():
    result = await rule_based_fallback(messages=[{"role": "user", "content": "hello there"}], tools=[])
    assert not result.escalated
    assert "limited mode" in result.reply_text.lower()
