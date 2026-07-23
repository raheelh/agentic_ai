import pytest
from savora_common.config import Settings
from savora_common.llm.client import AgentTurnResult, LLMClient, ToolSpec
from savora_common.models import ToolResult


@pytest.mark.asyncio
async def test_no_api_key_uses_default_escalation_when_no_fallback_given():
    client = LLMClient(Settings(anthropic_api_key=""))
    assert not client.is_live

    result = await client.run_agent_loop(
        system_prompt="You are a test agent.",
        messages=[{"role": "user", "content": "hi"}],
        tools=[],
    )
    assert isinstance(result, AgentTurnResult)
    assert result.escalated
    assert result.used_fallback


@pytest.mark.asyncio
async def test_no_api_key_uses_provided_rule_based_fallback():
    client = LLMClient(Settings(anthropic_api_key=""))

    async def rule_based_fallback(messages, tools):
        last_user_text = messages[-1]["content"]
        if "menu" in last_user_text.lower():
            return AgentTurnResult(reply_text="Here's today's menu highlights.")
        return AgentTurnResult(reply_text="Could you tell me more?")

    result = await client.run_agent_loop(
        system_prompt="You are a test agent.",
        messages=[{"role": "user", "content": "What's on the menu?"}],
        tools=[],
        fallback=rule_based_fallback,
    )
    assert result.used_fallback
    assert not result.escalated
    assert "menu" in result.reply_text.lower()


@pytest.mark.asyncio
async def test_tool_spec_schema_shape():
    async def handler(_input: dict) -> ToolResult:
        return ToolResult(ok=True, data={"echo": _input})

    spec = ToolSpec(
        name="echo",
        description="Echoes input back.",
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        handler=handler,
    )
    schema = spec.to_anthropic_schema()
    assert schema["name"] == "echo"
    assert schema["input_schema"]["required"] == ["text"]

    result = await spec.handler({"text": "hello"})
    assert result.ok
    assert result.data == {"echo": {"text": "hello"}}
