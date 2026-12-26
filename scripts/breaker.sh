#!/bin/bash
# The API's cost breaker. Usage: scripts/breaker.sh test | on | off | status
#   test    switches the API off the way the alarm would, checks it, and always switches it on again
#   on/off  switches the API by hand
# Needs the project's AWS login.
set -eu
cd "$(dirname "$0")/.."
NAME=adityas-demo-clinic
SITE="${SITE:-$(terraform -chdir=infra/app output -raw site_url)}"
export AWS_REGION=ap-south-1

status() { curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$SITE/api/health"; }

on() { aws lambda delete-function-concurrency --function-name "$NAME-api"; }

# wait_for on|off
wait_for() {
  local code
  for _ in $(seq 1 45); do
    code="$(status)"
    case "$1:$code" in on:200 | off:[45]??) echo "  OK    the API is $1 (health answers $code)"; return ;; esac
    sleep 2
  done
  echo "  FAIL  the API is not $1 (health answers $code)"
  return 1
}

case "${1:-}" in
  on) on; wait_for on ;;
  off) aws lambda put-function-concurrency --function-name "$NAME-api" --reserved-concurrent-executions 0 > /dev/null; wait_for off ;;
  status) echo "The API's health page answers $(status). 200 means on." ;;
  test)
    wait_for on
    trap on EXIT
    aws lambda invoke --function-name "$NAME-breaker" --query FunctionError --output text /dev/null | grep -qx None ||
      { echo "  FAIL  the breaker itself failed"; exit 1; }
    echo "  OK    the breaker ran"
    wait_for off
    page="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$SITE/")"
    [ "$page" = 200 ] || { echo "  FAIL  the website answers $page"; exit 1; }
    echo "  OK    the website itself stays up"
    trap - EXIT
    on
    wait_for on
    echo
    echo "THE BREAKER WORKS" ;;
  *) sed -n '2,6p' "$0"; exit 1 ;;
esac
