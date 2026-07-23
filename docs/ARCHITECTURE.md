# Savora — Agentic AI Restaurant Operations Platform

## 1. Problem statement

A 20–200 location restaurant chain wants to automate the operational loop that today
requires a store manager to mentally juggle five things at once:

1. **Talk to guests** — take orders and reservations over chat/voice/kiosk/web, answer
   menu questions (allergens, calories, substitutions), upsell intelligently.
2. **Run the kitchen** — forecast prep quantities, watch inventory burn-down, and
   automatically reorder from suppliers before a location runs out of an ingredient.
3. **Manage revenue & waste** — apply demand-based pricing at peak times and generate
   automatic markdown promotions on stock that is close to its use-by date instead of
   throwing it away.
4. **Take care of guests when things go wrong** — triage complaints, read sentiment,
   issue refunds/comps *within policy* automatically, and escalate to a human the
   moment a case touches money above a threshold or a safety issue (allergy, foreign
   object, illness claim).
5. **Get the food there** — once an order is ready, assign a courier (or hand off to a
   third-party delivery network), predict ETA, and keep the guest updated.

No single call to an LLM does this. It requires **specialized agents that own a piece
of the domain, a supervisor that plans and routes work across them, an event bus so
agents can react to each other asynchronously, shared long-term memory (RAG) for menu
and policy knowledge, and hard guardrails** because real money (refunds, supplier
orders, pricing) is on the line. That is the shape of problem this repository solves.

## 2. Agent roster

| Agent | Service | Responsibility | Key tools |
|---|---|---|---|
| **Orchestrator** | `orchestrator-agent` | Supervisor: owns the conversation/session, plans which domain agent(s) to call, enforces guardrails, drives human-in-the-loop hand-off | `route_to_agent`, `ask_human` |
| **Guest Experience** | `guest-experience-agent` | Conversational ordering & reservations, menu RAG, upsell | `search_menu`, `place_order`, `make_reservation`, `get_active_promos` |
| **Kitchen Ops** | `kitchen-ops-agent` | Demand forecasting, prep planning, inventory burn-down, supplier reordering | `check_inventory`, `create_supplier_order`, `forecast_demand` |
| **Pricing & Promotions** | `pricing-promo-agent` | Dynamic/surge pricing, waste-driven markdowns | `get_price`, `create_promotion`, `evaluate_waste_risk` |
| **Guest Care** | `guest-care-agent` | Sentiment analysis, complaint triage, in-policy refunds, escalation | `analyze_sentiment`, `issue_refund`, `create_escalation` |
| **Logistics** | `logistics-agent` | Courier assignment, ETA prediction, delivery status | `assign_courier`, `predict_eta`, `update_delivery_status` |

All six are independent, horizontally-scalable FastAPI services. The Orchestrator is
the only one guests/channels talk to directly (via the API Gateway); the rest are
reached either as **tools the Orchestrator calls synchronously** (HTTP, for
request/response work like "place this order") or as **event-driven reactors** (Kafka,
for background work like "an order just came in, update the prep forecast").

## 3. High-level architecture

```mermaid
flowchart TB
    subgraph Channels
        WEB[Web / Kiosk]
        CHAT[Chat / SMS]
        VOICE[Voice / IVR]
        POS[POS integration]
    end

    GW[API Gateway]

    subgraph Control Plane
        ORCH[Orchestrator Agent<br/>supervisor / LangGraph-style state machine]
        REDIS[(Redis<br/>session state + cache)]
    end

    subgraph Domain Agents
        GEA[Guest Experience Agent]
        KOA[Kitchen Ops Agent]
        PPA[Pricing & Promo Agent]
        GCA[Guest Care Agent]
        LOA[Logistics Agent]
    end

    BUS{{Kafka / Redpanda<br/>event bus}}
    PG[(Postgres + pgvector<br/>orders, menu, inventory, customers, RAG)]
    HUMAN[[Human-in-the-loop queue<br/>Slack / ops console]]
    LLM[[Claude API<br/>tool-calling]]

    WEB --> GW
    CHAT --> GW
    VOICE --> GW
    POS --> GW
    GW --> ORCH
    ORCH <--> REDIS
    ORCH -->|tool call, sync| GEA
    ORCH -->|tool call, sync| GCA
    ORCH -.->|escalate| HUMAN

    GEA -->|order.created| BUS
    GEA --> PG
    BUS -->|order.created| KOA
    BUS -->|inventory.low / near_expiry| PPA
    BUS -->|order.ready| LOA
    BUS -->|feedback.received| GCA
    KOA --> PG
    PPA --> PG
    GCA --> PG
    LOA --> PG
    GCA -.->|out-of-policy| HUMAN

    ORCH -. tool-calling .- LLM
    GEA -. tool-calling .- LLM
    KOA -. reasoning .- LLM
    PPA -. reasoning .- LLM
    GCA -. sentiment + reasoning .- LLM
    LOA -. reasoning .- LLM
```

## 4. Orchestration pattern

The Orchestrator implements a **supervisor / state-graph pattern** (the same shape as
LangGraph's `StateGraph`, implemented here directly on top of the Claude tool-calling
loop so the repo has no hard dependency on a specific orchestration framework):

1. A turn arrives with `session_id`, channel, and guest utterance/event.
2. The Orchestrator loads session state from Redis (conversation history, cart,
   active order id, loyalty tier).
3. Claude is called with the full **tool catalog** — each domain agent exposes its
   tools over HTTP with an OpenAPI-derived JSON schema, which the Orchestrator
   aggregates into Claude's `tools` parameter.
4. Claude decides whether to answer directly, call one tool, or call several tools in
   sequence/parallel (e.g. `search_menu` then `get_active_promos` then `place_order`).
5. Every tool call passes through the **guardrail layer** before execution
   (`shared/savora_common/guardrails/policy.py`): refund ceilings, allergy-safety
   checks, PII redaction, spend limits on supplier orders.
6. If a guardrail rejects an action or a tool signals `requires_human=True`, the
   Orchestrator writes a case to the **escalation queue** and returns a "a team member
   will follow up" response instead of guessing.
7. State is written back to Redis; domain events (order placed, refund issued) are
   published to Kafka so the other agents can react asynchronously without the
   Orchestrator needing to know who's listening.

```mermaid
sequenceDiagram
    participant G as Guest
    participant GW as API Gateway
    participant O as Orchestrator
    participant C as Claude (tool-calling)
    participant GEA as Guest Experience Agent
    participant KOA as Kitchen Ops Agent
    participant PPA as Pricing/Promo Agent
    participant Bus as Kafka

    G->>GW: "2 margherita pizzas, extra cheese, deliver to 12 Elm St"
    GW->>O: POST /v1/turns
    O->>C: messages + tool catalog
    C-->>O: tool_use: search_menu("margherita pizza")
    O->>GEA: GET /tools/search_menu
    GEA-->>O: menu item + allergens
    O->>C: tool_result
    C-->>O: tool_use: get_active_promos(store_id)
    O->>PPA: GET /tools/get_active_promos
    PPA-->>O: 10% off pizzas after 8pm
    O->>C: tool_result
    C-->>O: tool_use: place_order(items, address)
    O->>GEA: POST /tools/place_order (guardrail-checked)
    GEA->>Bus: publish order.created
    GEA-->>O: order confirmed, ETA pending
    Bus-->>KOA: order.created (async)
    KOA->>KOA: update prep forecast, check inventory
    O->>C: tool_result
    C-->>O: final guest-facing reply
    O-->>GW: confirmation + ETA
    GW-->>G: "You're all set! 2 margherita pizzas, 10% off, ETA 32 min"
```

## 5. Data & memory

- **Postgres (RDS in prod, `pgvector` extension)** is the system of record for orders,
  reservations, customers, inventory, supplier orders, refunds/escalations, and
  delivery status. See [`DATA_MODEL.md`](DATA_MODEL.md).
- **pgvector** also backs Retrieval-Augmented Generation over the menu catalog and the
  policy handbook (refund policy, allergy protocol) so agents answer from ground truth
  instead of hallucinating menu contents or policy limits.
- **Redis (ElastiCache in prod)** holds ephemeral session/conversation state and is
  used as a cache in front of Postgres for hot reads (menu, active promos).
- **Kafka (MSK/Redpanda)** is the event backbone. Topics: `orders.events`,
  `inventory.events`, `feedback.events`, `delivery.events`. Every agent is both a
  potential producer and consumer — this is what makes the system "multi-agent"
  rather than "one big function with steps."

## 6. Guardrails & human-in-the-loop

Autonomy is bounded on purpose (`shared/savora_common/guardrails/policy.py`):

- Refunds ≤ policy ceiling (default $35, configurable per store) and outside a
  "repeat refund" fraud pattern → auto-approved by Guest Care Agent.
- Refunds above ceiling, or any complaint mentioning allergy/illness/foreign object →
  **always** escalated to a human, never auto-resolved.
- Supplier orders above a spend threshold require a second signal (inventory truly
  below reorder point AND forecast confirms need) before auto-submission; otherwise
  queued for manager approval.
- All guardrail decisions are logged as structured audit events — every autonomous
  action is reconstructable after the fact.

## 7. Observability

Every service emits OpenTelemetry traces (propagated `session_id`/`order_id` across
HTTP and Kafka hops), Prometheus metrics (`/metrics`), and structured JSON logs. See
[`RUNBOOK.md`](RUNBOOK.md) for the on-call playbook and dashboards.

## 8. Deployment & scalability

- Each service is stateless and independently scaled via **HPA** on CPU/RPS and
  **KEDA** on Kafka consumer-lag (kitchen-ops, pricing-promo, guest-care, logistics
  all scale with event volume, not just HTTP traffic).
- Rollouts use **Argo Rollouts `blueGreen`** per service: the new version ("green")
  is deployed fully, smoke-tested against the preview service, then traffic is cut
  over atomically; the old version ("blue") is kept warm for a fast rollback window
  and auto-rolled-back if post-promotion analysis (error rate/latency from
  Prometheus) regresses.
- See [`infra/`](../infra) for Terraform (AWS: VPC, EKS, RDS, ElastiCache, MSK, ECR)
  and [`deploy/`](../deploy) for Helm charts, Argo Rollouts, and ArgoCD app-of-apps.
- CI/CD is GitHub Actions end-to-end: lint/test/scan on PR → build & push images on
  merge → auto-deploy to staging → manual-gated blue/green promotion to production.
  See [`.github/workflows`](../.github/workflows).
