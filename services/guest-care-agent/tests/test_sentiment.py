import pytest
from guest_care_app.sentiment import analyze_sentiment, lexicon_sentiment
from savora_common.config import Settings
from savora_common.llm.client import LLMClient


def test_lexicon_sentiment_detects_negative():
    result = lexicon_sentiment("The food was cold and the service was terrible")
    assert result["sentiment_score"] < 0
    assert result["category"] == "complaint"


def test_lexicon_sentiment_detects_positive():
    result = lexicon_sentiment("Absolutely amazing, delicious food and friendly staff")
    assert result["sentiment_score"] > 0
    assert result["category"] == "compliment"


def test_lexicon_sentiment_neutral_for_no_keywords():
    result = lexicon_sentiment("I ordered a pizza on Tuesday")
    assert result["category"] == "neutral"


def test_lexicon_sentiment_flags_safety_keywords():
    result = lexicon_sentiment("I had an allergic reaction after eating this")
    assert result["category"] == "safety"


@pytest.mark.asyncio
async def test_analyze_sentiment_without_llm_uses_lexicon_and_still_catches_safety():
    client = LLMClient(Settings(anthropic_api_key=""))
    assert not client.is_live

    result = await analyze_sentiment(client, "There was glass in my salad, I went to the hospital")
    assert result["category"] == "safety"


@pytest.mark.asyncio
async def test_analyze_sentiment_without_llm_falls_back_for_ordinary_complaint():
    client = LLMClient(Settings(anthropic_api_key=""))
    result = await analyze_sentiment(client, "The delivery was late and the food was cold")
    assert result["category"] == "complaint"
    assert result["method"] == "lexicon"
