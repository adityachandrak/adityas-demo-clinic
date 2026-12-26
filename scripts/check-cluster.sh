#!/bin/bash
# Tries the API inside the test cluster: does it answer, and does it keep answering during an update?
set -eu
SITE=http://127.0.0.1:8080/api
curl -fsS --retry 20 --retry-delay 1 --retry-all-errors "$SITE/health"; echo
count="$(curl -fsS "$SITE/services" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')"
[ "$count" = 16 ] || { echo "Expected 16 treatments, got $count"; exit 1; }
echo "  OK    16 treatments from the local database"

kubectl rollout restart deployment/api
failed=0
for _ in $(seq 1 80); do
  curl -fsS -o /dev/null --max-time 3 "$SITE/health" || failed=$((failed + 1))
  sleep 0.25
done
kubectl rollout status deployment/api --timeout=120s
[ "$failed" -le 1 ] || { echo "$failed of 80 requests failed during the update"; exit 1; }
echo "  OK    update under traffic: $failed of 80 requests failed"
