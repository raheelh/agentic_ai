# Savora — Agentic AI Restaurant Operations Platform

A working, end-to-end example of a **multi-agent system for a restaurant
chain**: six specialized AI agents plus a supervisor, coordinating over an
event bus and tool-calling HTTP APIs to handle ordering, kitchen operations,
dynamic pricing, guest care, and delivery logistics — with production
concerns (guardrails, observability, autoscaling, blue/green deploys,
CI/CD) built in rather than bolted on.

Read [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) first — it explains the
problem this solves and why it needs six agents instead of one prompt.

## The agents

| Agent | What it does |
|---|---|
| **Orchestrator** | Supervisor: routes a guest conversation across the other agents, enforces guardrails, drives human hand-off |
| **Guest Experience** | Ordering, reservations, menu Q&A, upsell |
| **Kitchen Ops** | Demand forecasting, inventory, auto supplier reordering |
| **Pricing & Promotions** | Peak-hour pricing, waste-driven markdown promotions |
| **Guest Care** | Sentiment analysis, complaint triage, in-policy refunds, escalation |
| **Logistics** | Courier assignment, ETA prediction, delivery status |

See [`docs/AGENTS.md`](docs/AGENTS.md) for each agent's tools/prompts/
guardrails, and [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) for the schema
and event topics tying them together.

## Repository layout

```
shared/           savora_common: the LLM client, event bus, guardrail engine,
                   domain models, and observability every service imports
services/         seven independently-deployable FastAPI microservices
                   (one per agent, plus the api-gateway)
db/                Postgres schema (init.sql for local, Alembic migrations
                   for staging/production) + seed data
infra/terraform/  AWS infrastructure: VPC, EKS, RDS+pgvector, ElastiCache,
                   MSK, ECR, Secrets Manager
deploy/helm/      Kubernetes: Argo Rollouts blue/green Rollouts, HPA/KEDA,
                   AnalysisTemplates, ExternalSecrets
deploy/argocd/    optional GitOps (pull-based) alternative to the CI push
.github/workflows/ CI/CD: lint/test/scan -> build/push -> deploy staging
                   (auto) -> deploy production (manual-gated blue/green)
tests/integration/ cross-service choreography test (order -> kitchen ->
                   delivery) run against a shared in-memory event bus
```

## Running it locally

```bash
cp .env.example .env    # optionally add ANTHROPIC_API_KEY; works without one
make up                 # docker compose: postgres+pgvector, redis, redpanda, all 7 services
make seed                # sample stores, menu, customers, inventory
make smoke               # health checks + one end-to-end guest turn
make down
```

Without `ANTHROPIC_API_KEY` set, every agent runs on its deterministic
rule-based fallback path instead of calling Claude (see
`shared/savora_common/llm/client.py`) — the system still functions, just
less flexibly. This is the same circuit-breaker path a real LLM outage
would trigger in production.

## Running the tests

```bash
make test     # or: pip install -r shared/requirements-dev.txt && pytest
```

98 tests: guardrail policy, LLM client fallback behavior, the event bus,
demand forecasting, pricing math, sentiment analysis, every tool endpoint
per agent (against in-memory fakes, no external services required), and two
integration tests that wire real tool registries + consumers from four
different services together against one shared event bus to prove the
order -> kitchen -> delivery choreography actually fires end to end.

## Deploying it

[`infra/terraform/README.md`](infra/terraform/README.md) and
[`deploy/helm/README.md`](deploy/helm/README.md) cover provisioning AWS and
deploying to the cluster respectively; [`docs/RUNBOOK.md`](docs/RUNBOOK.md)
covers on-call dashboards, the blue/green promote/rollback commands, and
common incidents. Short version: merge to `main` builds, scans, and pushes
every image, then auto-deploys to staging; production is a manual
`workflow_dispatch` with two separate approval gates (roll out the green
version, then promote it to take live traffic), backed by an
AnalysisTemplate that auto-aborts the rollout if error rate or p99 latency
regresses.

## What's real vs. illustrative here

Everything under `shared/` and `services/` is real, runnable, tested Python
— not pseudocode. `infra/terraform` and `deploy/helm` are real
Infrastructure-as-Code (structurally valid, written by hand) but describe an
AWS account and EKS cluster that don't exist yet; `terraform apply` and
`helm upgrade` were not run against a live cluster in the course of building
this. A handful of things are explicitly-labeled placeholders swappable for
the real thing (menu search is lexical, not embedding-based; ETA/courier
assignment are deterministic heuristics, not a real routing/dispatch API) —
each one is commented at its definition site with what a real
implementation would slot in.
