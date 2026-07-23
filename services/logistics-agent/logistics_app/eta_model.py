"""ETA prediction and courier assignment. Both are deliberately simple,
swappable heuristics -- no lat/lon or live traffic data is in scope for this
build-out -- but the function signatures are what a real implementation
(Google Distance Matrix API for `predict_eta`, DoorDash Drive/Uber Direct for
`assign_courier`) would slot into without changing any caller.

Distance is derived from a deterministic hash of the delivery address so the
same address always gets the same estimate locally/in tests, standing in for
a real geocoding + routing call.
"""

from __future__ import annotations

import hashlib

AVERAGE_SPEED_KMPH = 22.0  # urban delivery driving speed, includes stops
BUFFER_MINUTES = 5.0  # parking, hand-off, elevator, etc.

COURIER_POOL = [f"courier-{i}" for i in range(1, 6)]


def estimate_distance_km(delivery_address: str) -> float:
    digest = hashlib.sha256(delivery_address.strip().lower().encode()).hexdigest()
    # Map the hash to a plausible 0.5-8.0 km delivery radius.
    return 0.5 + (int(digest[:8], 16) % 750) / 100.0


def predict_eta(delivery_address: str, prep_time_minutes: float = 10.0) -> dict:
    distance_km = estimate_distance_km(delivery_address)
    drive_minutes = (distance_km / AVERAGE_SPEED_KMPH) * 60
    eta_minutes = round(prep_time_minutes + drive_minutes + BUFFER_MINUTES)
    return {"distance_km": round(distance_km, 2), "eta_minutes": eta_minutes}


def assign_courier(order_id: str) -> str:
    digest = hashlib.sha256(order_id.encode()).hexdigest()
    index = int(digest[:8], 16) % len(COURIER_POOL)
    return COURIER_POOL[index]
