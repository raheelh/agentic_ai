"""The one place autonomy gets bounded.

Every agent action that touches money, health/safety, or spend goes through
this module before it executes. The rest of the system (LLM prompts, tool
implementations) is trusted to be *wrong sometimes* — this module is what
keeps "wrong" from becoming "expensive or dangerous."

Design principle: guardrails never silently downgrade an action, they either
allow it, or they force a human into the loop. There is no third "do nothing"
path — a rejected autonomous action always becomes an escalation, because a
guest is always waiting on the other end.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import structlog

from savora_common.config import Settings
from savora_common.config import settings as default_settings

logger = structlog.get_logger(__name__)

# Keywords that always force human review, regardless of dollar amount.
# Deliberately over-inclusive: false positives cost a human 30 seconds,
# false negatives on an allergy claim cost a lot more.
SAFETY_KEYWORDS: tuple[str, ...] = (
    "allerg",
    "anaphyla",
    "epipen",
    "hospital",
    "ambulance",
    "poison",
    "food poisoning",
    "illness",
    "vomit",
    "foreign object",
    "glass",
    "metal shaving",
    "razor",
    "chok",
    "burn injury",
    "lawsuit",
    "lawyer",
    "sue",
)

# Very small, deliberately conservative PII patterns for log/prompt redaction.
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"(?<!\d)(\+?\d[\d\-. ]{7,}\d)(?!\d)")
_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")


@dataclass
class GuardrailDecision:
    allowed: bool
    requires_human: bool
    reason: str
    metadata: dict = field(default_factory=dict)

    def log(self, action: str) -> GuardrailDecision:
        logger.info(
            "guardrail_decision",
            action=action,
            allowed=self.allowed,
            requires_human=self.requires_human,
            reason=self.reason,
            **self.metadata,
        )
        return self


class GuardrailEngine:
    """Stateless policy checks. Takes settings so limits are configurable
    per-environment (and, in a fuller build-out, per-store) without code changes.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or default_settings

    # ---- Guest Care: refunds -------------------------------------------------
    def check_refund(
        self,
        *,
        amount: float,
        order_total: float,
        complaint_text: str,
        prior_refund_count_in_window: int,
    ) -> GuardrailDecision:
        safety_hit = self.contains_safety_keywords(complaint_text)
        if safety_hit:
            return GuardrailDecision(
                allowed=False,
                requires_human=True,
                reason="Complaint text matches a health/safety keyword; safety issues are never auto-resolved.",
                metadata={"safety_hit": True},
            ).log("issue_refund")

        if amount > order_total:
            return GuardrailDecision(
                allowed=False,
                requires_human=True,
                reason="Requested refund exceeds order total.",
            ).log("issue_refund")

        if amount > self.settings.refund_auto_approve_ceiling_usd:
            return GuardrailDecision(
                allowed=False,
                requires_human=True,
                reason=(
                    f"Refund ${amount:.2f} exceeds auto-approve ceiling "
                    f"${self.settings.refund_auto_approve_ceiling_usd:.2f}."
                ),
            ).log("issue_refund")

        if prior_refund_count_in_window >= self.settings.repeat_refund_max_count:
            return GuardrailDecision(
                allowed=False,
                requires_human=True,
                reason=(
                    f"Customer has {prior_refund_count_in_window} refunds in the last "
                    f"{self.settings.repeat_refund_lookback_days} days; possible abuse pattern."
                ),
            ).log("issue_refund")

        return GuardrailDecision(
            allowed=True,
            requires_human=False,
            reason="Within auto-approve policy.",
        ).log("issue_refund")

    # ---- Kitchen Ops: supplier spend ------------------------------------------
    def check_supplier_order(
        self,
        *,
        cost: float,
        inventory_below_reorder_point: bool,
        forecast_confirms_need: bool,
    ) -> GuardrailDecision:
        if not inventory_below_reorder_point:
            return GuardrailDecision(
                allowed=False,
                requires_human=True,
                reason="Inventory is not below its reorder point; refusing speculative supplier order.",
            ).log("create_supplier_order")

        if cost <= self.settings.supplier_order_auto_limit_usd:
            return GuardrailDecision(
                allowed=True,
                requires_human=False,
                reason="Below auto-submit spend limit and inventory confirms need.",
            ).log("create_supplier_order")

        if forecast_confirms_need:
            return GuardrailDecision(
                allowed=True,
                requires_human=False,
                reason="Above spend limit but demand forecast corroborates the need.",
            ).log("create_supplier_order")

        return GuardrailDecision(
            allowed=False,
            requires_human=True,
            reason="Above auto-submit spend limit and forecast does not corroborate; needs manager approval.",
        ).log("create_supplier_order")

    # ---- Pricing & Promotions: surge/markdown bounds --------------------------
    def check_price_multiplier(self, *, multiplier: float) -> GuardrailDecision:
        lo, hi = self.settings.price_multiplier_min, self.settings.price_multiplier_max
        if lo <= multiplier <= hi:
            return GuardrailDecision(
                allowed=True, requires_human=False, reason=f"Multiplier {multiplier} within [{lo}, {hi}]."
            ).log("set_price_multiplier")
        return GuardrailDecision(
            allowed=False,
            requires_human=True,
            reason=f"Multiplier {multiplier} outside allowed band [{lo}, {hi}].",
        ).log("set_price_multiplier")

    # ---- Guest Experience: allergy safety on orders ---------------------------
    def check_order_allergens(
        self, *, ordered_allergens: list[str], customer_allergy_profile: list[str], guest_confirmed: bool
    ) -> GuardrailDecision:
        conflicts = set(a.lower() for a in ordered_allergens) & set(
            a.lower() for a in customer_allergy_profile
        )
        if not conflicts:
            return GuardrailDecision(allowed=True, requires_human=False, reason="No allergen conflict.").log(
                "place_order"
            )
        if guest_confirmed:
            return GuardrailDecision(
                allowed=True,
                requires_human=False,
                reason=f"Guest explicitly confirmed ordering despite known allergen(s): {sorted(conflicts)}.",
                metadata={"confirmed_conflicts": sorted(conflicts)},
            ).log("place_order")
        return GuardrailDecision(
            allowed=False,
            requires_human=True,
            reason=f"Order contains allergen(s) {sorted(conflicts)} matching guest profile; needs explicit confirmation.",
        ).log("place_order")

    # ---- Shared helpers --------------------------------------------------------
    @staticmethod
    def contains_safety_keywords(text: str) -> bool:
        lowered = text.lower()
        return any(kw in lowered for kw in SAFETY_KEYWORDS)

    @staticmethod
    def redact_pii(text: str) -> str:
        text = _EMAIL_RE.sub("[redacted-email]", text)
        text = _CARD_RE.sub("[redacted-card]", text)
        text = _PHONE_RE.sub("[redacted-phone]", text)
        return text
