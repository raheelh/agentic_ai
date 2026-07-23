# Operations runbook

## Dashboards & signals

| Signal | Where | Alert threshold |
|---|---|---|
| Orchestrator p95 latency | Grafana `savora-orchestrator` dashboard (from OTel traces) | > 2.5s for 5m |
| Tool-call error rate (per domain agent) | Prometheus `savora_tool_call_errors_total` | > 2% over 5m |
| Kafka consumer lag | Prometheus `kafka_consumergroup_lag` (via KEDA scaler metrics) | > 5000 msgs sustained 10m |
| Guardrail rejections | Prometheus `savora_guardrail_rejections_total{action}` | spike > 3x baseline |
| Escalation queue depth | Postgres `escalations WHERE status='open'` (exported metric) | > 25 open, > 30m old |
| LLM token spend | Prometheus `savora_llm_tokens_total` × pricing | budget alert, not paging |

## Deploy

Standard path is **fully automated CI/CD** (`.github/workflows`): merge to `main` →
build/scan/push images → auto-deploy to `staging` → smoke tests → manual approval
gate → Argo Rollouts **blue/green** promotion to `production`.

Manual promote/abort (break-glass, requires `kubectl`/`kubectl-argo-rollouts` access):

```bash
# Watch a rollout
kubectl argo rollouts get rollout guest-experience-agent -n savora-prod --watch

# Promote the "green" (preview) version to receive live traffic
kubectl argo rollouts promote guest-experience-agent -n savora-prod

# Abort and fall back to the last stable ("blue") version
kubectl argo rollouts undo guest-experience-agent -n savora-prod
```

Argo Rollouts is configured with an `AnalysisTemplate` (`deploy/helm/savora-agent/templates/analysistemplate.yaml`)
that queries Prometheus for error-rate and latency after promotion; on failure it
auto-aborts and routes traffic back to blue with no human action required.

## Common incidents

**Escalation queue backing up** — check `guest-care-agent` pod logs and Kafka
consumer lag on `feedback.events`. Usually either an LLM provider outage (falls back
to rule-based sentiment automatically, see `guest-care-agent/app/sentiment.py`) or a
guardrail misconfiguration flooding everything to `requires_human=True`.

**Kitchen ops not reordering** — verify `inventory.events` is flowing
(`kubectl exec` into a `kitchen-ops-agent` pod, check `/health/kafka`), and check
`SupplierOrder` spend-limit guardrail isn't rejecting legitimate reorders (audit log
in Postgres `guardrail_audit` table).

**Bad rollout in prod** — Argo Rollouts should auto-abort via the AnalysisTemplate.
If it doesn't (e.g. regression isn't visible in the analyzed metrics), run the manual
`undo` above immediately, then file the gap in the AnalysisTemplate as a follow-up.

**LLM provider outage** — every agent's LLM client
(`shared/savora_common/llm/client.py`) has a circuit breaker + deterministic
rule-based fallback path so the system degrades to "simpler but still functioning"
rather than hard-failing guest-facing flows.

## Local dev

```bash
make up          # docker-compose: postgres+pgvector, redis, redpanda, all 7 services
make seed         # load sample stores/menu/customers/inventory
make smoke        # run scripts/smoke_test.sh against local gateway
make down
```
