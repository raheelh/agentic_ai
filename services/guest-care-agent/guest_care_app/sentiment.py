"""Sentiment analysis: Claude for nuance when available, a small lexicon
scorer as the always-available fallback (shares the LLMClient circuit
breaker in savora_common.llm.client). Both paths return the same shape so
callers never need to know which one ran.

Safety-keyword detection is deliberately NOT delegated to the LLM: it runs
the deterministic regex first and short-circuits straight to category
"safety" if it hits, regardless of what an LLM would have said. Guardrails
in savora_common.guardrails.policy treat "safety" the same way -- always
escalate -- so this is the one place in the pipeline that must not depend on
model behavior.
"""

from __future__ import annotations

import json
import re

from savora_common.llm.client import LLMClient

_NEGATIVE_WORDS: dict[str, float] = {
    "cold": -0.3,
    "late": -0.3,
    "rude": -0.5,
    "terrible": -0.8,
    "awful": -0.8,
    "disgusting": -0.8,
    "worst": -0.7,
    "slow": -0.3,
    "wrong": -0.4,
    "missing": -0.4,
    "burnt": -0.5,
    "raw": -0.4,
    "stale": -0.4,
    "disappointed": -0.5,
    "unacceptable": -0.6,
    "angry": -0.5,
    "never again": -0.7,
}
_POSITIVE_WORDS: dict[str, float] = {
    "great": 0.6,
    "delicious": 0.7,
    "amazing": 0.8,
    "excellent": 0.8,
    "love": 0.6,
    "perfect": 0.7,
    "fantastic": 0.8,
    "friendly": 0.4,
    "fast": 0.3,
    "fresh": 0.3,
    "best": 0.6,
    "wonderful": 0.7,
}
SAFETY_PATTERN = re.compile(
    r"allerg|anaphyla|hospital|ambulance|poison|illness|vomit|foreign object|glass|chok",
    re.IGNORECASE,
)


def lexicon_sentiment(text: str) -> dict:
    lowered = text.lower()
    score = 0.0
    hits = 0
    for word, weight in {**_NEGATIVE_WORDS, **_POSITIVE_WORDS}.items():
        if word in lowered:
            score += weight
            hits += 1
    normalized = max(-1.0, min(1.0, score / hits if hits else 0.0))
    if SAFETY_PATTERN.search(lowered):
        category = "safety"
    elif normalized < -0.2:
        category = "complaint"
    elif normalized > 0.2:
        category = "compliment"
    else:
        category = "neutral"
    return {"sentiment_score": round(normalized, 3), "category": category, "method": "lexicon"}


async def analyze_sentiment(llm_client: LLMClient, text: str) -> dict:
    if SAFETY_PATTERN.search(text.lower()):
        result = lexicon_sentiment(text)
        result["category"] = "safety"
        return result

    async def fallback(_message: str) -> str:
        return json.dumps(lexicon_sentiment(text))

    raw = await llm_client.complete(
        system_prompt=(
            "Analyze restaurant guest feedback. Respond with ONLY a JSON object of the "
            'form {"sentiment_score": <float from -1 to 1>, "category": "compliment" | '
            '"complaint" | "neutral" | "safety"}. Use "safety" only for allergic '
            "reaction, illness, or foreign-object complaints."
        ),
        user_message=text,
        fallback=fallback,
    )
    try:
        parsed = json.loads(raw)
        return {
            "sentiment_score": float(parsed["sentiment_score"]),
            "category": parsed["category"],
            # The fallback path already returns method="lexicon" baked into
            # its JSON; a genuine LLM response won't set it, hence the default.
            "method": parsed.get("method", "llm"),
        }
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return lexicon_sentiment(text)
