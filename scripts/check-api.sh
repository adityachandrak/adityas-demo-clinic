#!/bin/bash
# Tries the live API the way the website will. Usage: scripts/check-api.sh https://<site>
# It books one demo visit and cancels it again.
set -u
SITE="${1:?Usage: scripts/check-api.sh https://your-site}"
SITE="${SITE%/}"
BODY="$(mktemp)"
trap 'rm -f "$BODY"' EXIT
failed=0

# call METHOD PATH TOKEN [JSON] -> puts the status in $status and the answer in $BODY
call() {
  local args=(-s -o "$BODY" -w '%{http_code}' --max-time 30 -X "$1" "$SITE/api$2")
  if [ -n "$3" ]; then args+=(-H "x-clinic-token: $3"); fi
  if [ "$1" != GET ]; then
    # CloudFront needs the fingerprint of the body to sign the request.
    args+=(-H 'content-type: application/json' --data-raw "${4:-}"
           -H "x-amz-content-sha256: $(printf '%s' "${4:-}" | shasum -a 256 | cut -d' ' -f1)")
  fi
  status="$(curl "${args[@]}")"
}

# expect STATUS LABEL
expect() {
  if [ "$status" = "$1" ]; then
    echo "  OK    $2"
  else
    echo "  FAIL  $2 (expected $1, got $status): $(head -c 300 "$BODY")"
    failed=1
  fi
}

# read_json EXPRESSION, where d is the answer
read_json() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print($1)" "$BODY" 2>/dev/null; }

echo "Public"
call GET /health ""; expect 200 "health"
call GET /services ""; expect 200 "services: $(read_json 'len(d)')"
service="$(read_json '[s for s in d if s["durationMinutes"] == 60][0]["id"]')"
call GET /doctors ""; expect 200 "doctors: $(read_json 'len(d)')"
call GET /jobs ""; expect 200 "open jobs: $(read_json 'len(d)')"

echo "Demo logins"
for role in patient staff accountant doctor admin; do
  call POST /demo-session "" "{\"role\":\"$role\"}"; expect 201 "$role signs in"
  token="$(read_json 'd["token"]')"
  case "$role" in patient) patient="$token" ;; staff) staff="$token" ;; accountant) accountant="$token" ;;
    doctor) doctor="$token" ;; admin) admin="$token" ;; esac
done

echo "Permissions"
call GET /me ""; expect 401 "no login: refused"
call GET /me "not.a.token"; expect 401 "fake token: refused"
call GET /patients "$patient"; expect 403 "patient cannot list patients"
call GET /stock "$patient"; expect 403 "patient cannot see stock"
call GET /audit?date="$(TZ=Asia/Kolkata date +%F)" "$doctor"; expect 403 "doctor cannot see the audit log"
call GET /patients "$accountant"; expect 403 "accountant cannot list patients"
call GET /patients "$staff"; expect 200 "staff sees patients: $(read_json 'len(d)')"
other="$(read_json 'd[-1]["id"]')"
call GET "/patients/$other/record" "$staff"; expect 403 "staff cannot open a clinical record"
call GET "/patients/$other/record" "$patient"; expect 404 "patient cannot open someone else's record"
call GET "/patients/$other/record" "$doctor"; expect 200 "doctor opens a clinical record"
call GET /stock "$staff"; expect 200 "stock items: $(read_json 'len(d)')"
call GET "/reports/finance?month=$(TZ=Asia/Kolkata date +%Y-%m)" "$admin"; expect 200 "finance report"

echo "Reports"
mine="$(call GET /me "$patient"; read_json 'd["patientId"]')"
call GET "/patients/$mine/record" "$patient"; expect 200 "patient opens their own record"
report="$(read_json '[r for r in d["reports"] if r["canOpen"]][0]["id"]')"
call GET "/patients/$mine/reports/$report" "$patient"; expect 200 "link for a sample report"
status="$(curl -s -o "$BODY" -w '%{http_code}' --max-time 30 "$(read_json 'd["url"]')")"
[ "$(head -c 5 "$BODY")" = "%PDF-" ] || status="$status, not a PDF"
expect 200 "sample report downloads"
sample="$(printf '%%PDF-1.4\nTest file from check-api.sh')"
call POST "/patients/$mine/uploads" "$patient" "{\"contentType\":\"application/pdf\",\"sizeBytes\":${#sample}}"
expect 201 "form for an upload"
upload="$(read_json 'd["id"]')"
target="$(read_json 'd["url"]')"
form=()
while IFS= read -r field; do form+=(--form-string "$field"); done < <(read_json '"\n".join(k + "=" + v for k, v in d["fields"].items())')
status="$(curl -s -o "$BODY" -w '%{http_code}' --max-time 30 "${form[@]}" --form-string "file=$sample" "$target")"
expect 204 "storage accepts the file"
call PUT "/patients/$mine/uploads/$upload" "$patient"; expect 200 "the file is checked and listed"
call GET "/patients/$mine/reports/$upload" "$patient"; expect 403 "a visitor's file cannot be opened"

echo "Booking"
visit=""
for days in 1 2 3 4 5 6 7; do
  day="$(python3 -c "from datetime import *; print((datetime.now(timezone(timedelta(hours=5,minutes=30)))+timedelta(days=$days)).date())")"
  call GET "/slots?date=$day&serviceId=$service" ""
  if [ "$(read_json 'len(d)')" -gt 0 ] 2>/dev/null; then break; fi
done
expect 200 "free slots on $day: $(read_json 'len(d)')"
visit="$(read_json "json.dumps({**d[0], 'serviceId': '$service'})")"
call POST /appointments "$patient" "$visit"; expect 201 "patient books a slot"
booked="$(read_json 'd["id"]')"
call POST /appointments "$patient" "$visit"; expect 409 "same slot again: refused"
call PATCH "/appointments/$booked" "$patient" '{"status":"cancelled"}'; expect 200 "patient cancels it"

echo
if [ "$failed" = 0 ]; then echo "ALL CHECKS PASSED"; else echo "SOMETHING FAILED"; exit 1; fi
