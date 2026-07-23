#!/usr/bin/env bash
# Basic smoke test against a running `make up` stack (or staging, via
# SAVORA_GATEWAY_URL). Exercises health checks on every service and one
# end-to-end guest turn through the API Gateway -> Orchestrator.
set -euo pipefail

GATEWAY_URL="${SAVORA_GATEWAY_URL:-http://localhost:8000}"
SERVICES=(
  "http://localhost:8000/health:api-gateway"
  "http://localhost:8001/health:orchestrator-agent"
  "http://localhost:8002/health:guest-experience-agent"
  "http://localhost:8003/health:kitchen-ops-agent"
  "http://localhost:8004/health:pricing-promo-agent"
  "http://localhost:8005/health:guest-care-agent"
  "http://localhost:8006/health:logistics-agent"
)

echo "== health checks =="
fail=0
for entry in "${SERVICES[@]}"; do
  url="${entry%%:*}"
  # entry may contain a second colon (http://), so split on last ':' segment name instead
  name="${entry##*:}"
  if curl -fsS "$url" >/dev/null 2>&1; then
    echo "OK   $name"
  else
    echo "FAIL $name ($url)"
    fail=1
  fi
done

echo "== end-to-end guest turn =="
if curl -fsS -X POST "$GATEWAY_URL/v1/turns" \
  -H "Content-Type: application/json" \
  -d '{"session_id": "smoke-test", "channel": "web", "store_id": null, "message": "What'"'"'s on the menu?"}' \
  | tee /tmp/savora_smoke_response.json; then
  echo
  echo "OK   end-to-end turn"
else
  echo "FAIL end-to-end turn"
  fail=1
fi

exit "$fail"
