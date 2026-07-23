from logistics_app.eta_model import assign_courier, estimate_distance_km, predict_eta


def test_estimate_distance_is_deterministic():
    d1 = estimate_distance_km("12 Elm St")
    d2 = estimate_distance_km("12 Elm St")
    assert d1 == d2
    assert 0.5 <= d1 <= 8.0


def test_estimate_distance_varies_by_address():
    assert estimate_distance_km("12 Elm St") != estimate_distance_km("500 Oak Ave")


def test_predict_eta_includes_prep_time_and_buffer():
    result = predict_eta("12 Elm St", prep_time_minutes=15.0)
    assert result["eta_minutes"] >= 15.0 + 5.0  # at least prep + buffer
    assert result["distance_km"] > 0


def test_assign_courier_is_deterministic_and_within_pool():
    c1 = assign_courier("order-123")
    c2 = assign_courier("order-123")
    assert c1 == c2
    assert c1.startswith("courier-")


def test_assign_courier_distributes_across_pool():
    couriers = {assign_courier(f"order-{i}") for i in range(50)}
    assert len(couriers) > 1
