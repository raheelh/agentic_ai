# Agent specifications

Every agent shares the same skeleton (`shared/savora_common/llm/client.py` +
`agent_loop` helper): system prompt → Claude tool-calling loop with a bounded number
of steps → guardrail-checked tool execution → structured response. This document
specifies what makes each agent different: its prompt, its tools, its guardrails, and
what it publishes/consumes on the event bus.

## Orchestrator Agent (`orchestrator-agent`)

- **Role**: supervisor. Never touches domain data directly — every action goes
  through a domain agent's tool endpoint.
- **State**: Redis-backed session (`session:{id}`) with conversation history, cart,
  active order id, resolved customer id.
- **Tool catalog**: dynamically aggregated at startup from each domain agent's
  `/tools/catalog` endpoint (OpenAPI-derived JSON schema), so adding a new domain
  agent requires zero changes to the Orchestrator.
- **Guardrails**: enforces `requires_human` contract — any tool response with
  `requires_human: true` short-circuits the loop and creates an escalation instead of
  letting Claude keep going.
- **Escalation UX**: on escalation, replies to the guest with a bounded, honest
  message ("a team member will follow up within X minutes") and posts to the
  human-in-the-loop queue (`escalations` table + Slack webhook stub).

## Guest Experience Agent (`guest-experience-agent`)

- **Role**: ordering + reservations + menu Q&A + upsell.
- **Memory**: RAG over `menu_item_embeddings` (pgvector) for menu Q&A grounded in the
  real catalog (no hallucinated dishes/prices/allergens).
- **Tools**: `search_menu`, `get_item_detail`, `place_order`, `make_reservation`,
  `get_active_promos` (calls pricing-promo-agent), `suggest_upsell`.
- **Guardrail**: `place_order` refuses items flagged with an allergen present in the
  customer's `allergy_profile` unless the guest explicitly confirms; that confirmation
  is logged.
- **Publishes**: `order.created`, `order.cancelled` on `orders.events`;
  `reservation.created`.

## Kitchen Ops Agent (`kitchen-ops-agent`)

- **Role**: keep the kitchen stocked and prepped without human babysitting.
- **Consumes**: `order.created`/`order.ready` (feeds a rolling demand forecast per
  menu item per store) — see `forecasting.py` for the (deliberately simple,
  swappable) exponential-weighted-moving-average + day-of-week seasonality model.
- **Tools**: `check_inventory`, `forecast_demand`, `create_supplier_order`.
- **Guardrail**: `create_supplier_order` above `SUPPLIER_ORDER_AUTO_LIMIT` requires
  both (a) inventory below reorder point and (b) forecast confirming near-term need;
  otherwise it's queued for manager approval rather than rejected outright — kitchen
  ops shouldn't block on a human for routine restocks, but big spends get a second
  look.
- **Publishes**: `inventory.low`, `inventory.near_expiry`, `supplier_order.placed` on
  `inventory.events`.

## Pricing & Promotions Agent (`pricing-promo-agent`)

- **Role**: dynamic pricing at peak demand, markdown promotions to move
  near-expiry stock before it's wasted.
- **Consumes**: `inventory.near_expiry` → evaluates whether a promotion clears the
  risk within its shelf life; `order.created` volume → informs peak-time multipliers.
- **Tools**: `get_price` (base price × active multiplier/discount), `create_promotion`,
  `evaluate_waste_risk`.
- **Guardrail**: price multipliers are clamped to a configurable band
  (default 0.5×–1.3×) — no runaway surge pricing, no below-cost giveaways without a
  waste-justified promotion code.
- **Publishes**: `promotion.created` (informational, consumed by nothing yet but
  available for a future loyalty/marketing agent).

## Guest Care Agent (`guest-care-agent`)

- **Role**: read the room, fix what can be fixed automatically, escalate what can't.
- **Consumes**: `feedback.received` events (from api-gateway forms, post-order
  surveys) plus direct complaint turns routed by the Orchestrator.
- **Tools**: `analyze_sentiment` (LLM-based, with a rule-based keyword fallback if the
  LLM is unavailable — see `sentiment.py`), `issue_refund`, `create_escalation`,
  `notify_slack`.
- **Guardrail** (the strictest in the system): refunds ≤ policy ceiling AND no
  allergy/illness/foreign-object keywords AND customer not already at the "repeat
  refund" fraud threshold → auto-approved. Anything else → **always** escalated,
  never auto-decided. This is intentionally conservative: money and health/safety
  are the two things this system will not let an LLM decide alone.
- **Publishes**: `refund.issued`, `escalation.created`.

## Logistics Agent (`logistics-agent`)

- **Role**: get the order from kitchen to guest.
- **Consumes**: `order.ready` → assigns a courier (or hands off to a third-party
  network stub) and predicts ETA (`eta_model.py`, distance/prep-time/traffic-factor
  heuristic, swappable for a real ML model without changing the interface).
- **Tools**: `assign_courier`, `predict_eta`, `update_delivery_status`.
- **Guardrail**: won't assign a courier to an order that hasn't cleared payment/
  guardrail checks upstream (defense in depth — trusts but verifies order status).
- **Publishes**: `delivery.assigned`, `delivery.status_changed` on `delivery.events`.

## Why tool-calling agents instead of one prompt with a giant system message

Each agent's prompt + tool set is small enough to keep in Claude's context reliably,
each has an independently scalable/deployable service (see `deploy/`), each can be
owned by a different team, and each can fail or degrade (rule-based fallback)
independently without taking the whole guest experience down. The Orchestrator is the
only place that needs to reason across all of them, and it does so through tool
schemas, not by inlining everyone else's logic.
