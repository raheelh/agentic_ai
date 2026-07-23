from savora_common.config import Settings
from savora_common.guardrails.policy import GuardrailEngine


def make_engine() -> GuardrailEngine:
    return GuardrailEngine(
        Settings(
            refund_auto_approve_ceiling_usd=35.0,
            repeat_refund_lookback_days=30,
            repeat_refund_max_count=2,
            supplier_order_auto_limit_usd=500.0,
            price_multiplier_min=0.5,
            price_multiplier_max=1.3,
        )
    )


def test_refund_within_ceiling_auto_approved():
    engine = make_engine()
    decision = engine.check_refund(
        amount=20.0, order_total=50.0, complaint_text="my pizza arrived cold", prior_refund_count_in_window=0
    )
    assert decision.allowed
    assert not decision.requires_human


def test_refund_above_ceiling_escalates():
    engine = make_engine()
    decision = engine.check_refund(
        amount=100.0, order_total=150.0, complaint_text="order was late", prior_refund_count_in_window=0
    )
    assert not decision.allowed
    assert decision.requires_human


def test_refund_with_safety_keyword_always_escalates_even_if_cheap():
    engine = make_engine()
    decision = engine.check_refund(
        amount=5.0,
        order_total=20.0,
        complaint_text="I think there was glass in my salad",
        prior_refund_count_in_window=0,
    )
    assert not decision.allowed
    assert decision.requires_human
    assert decision.metadata.get("safety_hit") is True


def test_repeat_refund_pattern_escalates():
    engine = make_engine()
    decision = engine.check_refund(
        amount=10.0, order_total=30.0, complaint_text="wrong order", prior_refund_count_in_window=2
    )
    assert not decision.allowed
    assert decision.requires_human


def test_refund_exceeding_order_total_rejected():
    engine = make_engine()
    decision = engine.check_refund(
        amount=60.0, order_total=50.0, complaint_text="not happy", prior_refund_count_in_window=0
    )
    assert not decision.allowed


def test_supplier_order_below_limit_with_need_auto_approved():
    engine = make_engine()
    decision = engine.check_supplier_order(
        cost=200.0, inventory_below_reorder_point=True, forecast_confirms_need=False
    )
    assert decision.allowed


def test_supplier_order_without_reorder_signal_rejected():
    engine = make_engine()
    decision = engine.check_supplier_order(
        cost=100.0, inventory_below_reorder_point=False, forecast_confirms_need=True
    )
    assert not decision.allowed
    assert decision.requires_human


def test_supplier_order_above_limit_needs_forecast_confirmation():
    engine = make_engine()
    rejected = engine.check_supplier_order(
        cost=1000.0, inventory_below_reorder_point=True, forecast_confirms_need=False
    )
    assert not rejected.allowed

    approved = engine.check_supplier_order(
        cost=1000.0, inventory_below_reorder_point=True, forecast_confirms_need=True
    )
    assert approved.allowed


def test_price_multiplier_band():
    engine = make_engine()
    assert engine.check_price_multiplier(multiplier=1.1).allowed
    assert not engine.check_price_multiplier(multiplier=2.0).allowed
    assert not engine.check_price_multiplier(multiplier=0.1).allowed


def test_allergen_conflict_without_confirmation_escalates():
    engine = make_engine()
    decision = engine.check_order_allergens(
        ordered_allergens=["peanut"], customer_allergy_profile=["Peanut", "shellfish"], guest_confirmed=False
    )
    assert not decision.allowed
    assert decision.requires_human


def test_allergen_conflict_with_explicit_confirmation_allowed():
    engine = make_engine()
    decision = engine.check_order_allergens(
        ordered_allergens=["peanut"], customer_allergy_profile=["peanut"], guest_confirmed=True
    )
    assert decision.allowed
    assert not decision.requires_human


def test_redact_pii():
    text = GuardrailEngine.redact_pii("Reach me at jane@example.com or 415-555-1234")
    assert "jane@example.com" not in text
    assert "415-555-1234" not in text
