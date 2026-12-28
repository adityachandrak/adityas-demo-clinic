#!/bin/bash
# Tries the live API the way the website will. Usage: scripts/check-api.sh https://<site>
# It cancels one demo visit and completes another, whose bill stays open until the nightly reset, and declines one
# simulated payment. SKIP_AI=1 leaves out the checks that use Google's free quota.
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

# Nothing here sends an email: there are only 40 a day.
echo "Own accounts"
call POST /accounts "" '{"name":"Test","email":"check@example.com","password":"tooshort"}'; expect 400 "weak password: refused"
call POST /accounts/confirmation "" '{"email":"check@example.com","code":"000000"}'; expect 400 "wrong code: refused"
call POST /sessions "" '{"email":"check@example.com","password":"Not-a-password-1"}'; expect 401 "unknown account: refused"
call POST /accounts/password "" '{"email":"check@example.com","code":"000000","password":"Not-a-password-1"}'; expect 400 "new password with a wrong code: refused"
call POST /sessions/code "" '{"ticket":"made-up","code":"000000"}'; expect 401 "app code without the password: refused"
call GET /me/authenticator "$patient"; expect 403 "shared login has no account settings"
call GET /role-requests "$patient"; expect 403 "patient cannot see who asks for a role"
call GET /role-requests "$admin"
[ "$(read_json 'any(r["sample"] for r in d) and not any(r["canDecide"] for r in d if not r["sample"])')" = True ] ||
  status="$status, but the wrong ones"
expect 200 "demo admin can decide on samples only"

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
started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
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

echo "Stock"
# How many of an item are on the shelf, or reserved.
shelf() { call GET /stock "$staff"; read_json "[i['$2'] for i in d if i['name'].startswith('$1')][0]"; }
held="$(shelf Paracetamol reserved)"
item="$(read_json '[i["id"] for i in d if i["name"].startswith("Paracetamol")][0]')"
call GET /medicines "$staff"; expect 200 "front desk sees medicine to hand over or collect: $(read_json 'len(d)')"
known="$(read_json 'json.dumps([m["id"] for m in d])')"
call POST "/patients/$mine/prescriptions" "$doctor" \
  "{\"medicines\":[{\"name\":\"x\",\"dosage\":\"Demo only\",\"days\":1,\"stockItemId\":\"$item\",\"quantity\":1}]}"
expect 201 "dentist gives medicine from the clinic's stock"
now="$(shelf Paracetamol reserved)"
if [ "$now" -gt "$held" ] 2>/dev/null; then status=200; else status="$now reserved"; fi
expect 200 "it is reserved at once"
call GET /medicines "$staff"
given="$(read_json "[m['id'] for m in d if m['id'] not in $known][0]")"
call POST "/medicines/$given/cancellation" "$staff"; expect 200 "not wanted: the front desk takes it off the bill"
now="$(shelf Paracetamol reserved)"
[ "$now" = "$held" ] || status="$status, but $now reserved instead of $held"
expect 200 "it is free again"

gloves="$(shelf "Nitrile gloves" quantity)"
call GET /services ""
service="$(read_json '[s for s in d if s["name"] == "Check-up and advice"][0]["id"]')"
call GET "/slots?date=$day&serviceId=$service" ""
visit="$(read_json "json.dumps({**d[-1], 'serviceId': '$service'})")"
call POST /appointments "$patient" "$visit"; expect 201 "patient books a check-up"
booked="$(read_json 'd["id"]')"
call PATCH "/appointments/$booked" "$staff" '{"status":"checked_in"}'; expect 200 "front desk checks them in"
call PATCH "/appointments/$booked" "$staff" '{"status":"completed"}'; expect 200 "the visit is completed"
for _ in $(seq 15); do
  sleep 2
  now="$(shelf "Nitrile gloves" quantity)"
  if [ "$now" -lt "$gloves" ] 2>/dev/null; then break; fi
done
[ "$now" -lt "$gloves" ] 2>/dev/null || status="$status, but still $now"
expect 200 "gloves left the stock by themselves: $gloves, now $now"

echo "Pay now"
call GET /invoices "$patient"
bill="$(read_json 'next((b["id"] for b in d if b["status"] != "paid"), "")')"
if [ -n "$bill" ]; then
  call POST "/invoices/$bill/online-payments" "$staff"; expect 403 "only the patient pays online"
  call POST "/invoices/$bill/online-payments" "$patient"; expect 201 "patient starts a simulated payment"
  payment="$(read_json 'd["id"]')"
  call POST "/invoices/$bill/online-payments/$payment/decision" "$patient" '{"approve":false,"method":"upi"}'
  [ "$(read_json 'd["status"]')" = failed ] || status="$status, but not declined"
  expect 200 "patient declines it"
  call GET /invoices "$patient"
  [ "$(read_json "[b['status'] for b in d if b['id'] == '$bill'][0] != 'paid'")" = True ] || status="$status, but it is paid"
  expect 200 "the bill is still open"
else
  echo "  --    the demo patient has no open bill, so Pay now was not tried"
fi

echo "Automation"
call GET /messages "$staff"; expect 403 "only patients have messages"
call GET /automations "$patient"; expect 403 "patient cannot see the automation log"
call POST /automations/morning "$staff"; expect 403 "only an admin can run the morning work"
new="len({m['title'] for m in d if m['at'] >= '$started'} & {'Your visit is booked', 'Your visit was cancelled'})"
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
  call GET /messages "$patient"
  if [ "$(read_json "$new")" = 2 ]; then break; fi
  sleep 3
done
[ "$(read_json "$new")" = 2 ] || status="$status, but $(read_json "$new") of 2 messages"
expect 200 "the booking and the cancellation each sent a message"
call GET /automations "$admin"
[ "$(read_json "len(d) > 0")" = True ] || status="$status, but empty"
expect 200 "automation log: $(read_json 'len(d)') lines"

if [ -z "${SKIP_AI:-}" ]; then
echo "AI assistant"
call GET /assistant ""; expect 401 "no login: refused"
call GET /assistant "$accountant"; expect 403 "accountant has no assistant"
call GET /assistant "$patient"
[ "$(read_json 'd["available"]')" = True ] || status="$status, switched off"
expect 200 "assistant is on"
# The region check must see the visitor's real address, even when the visitor sends a false one.
seen="$(curl -4 -s --max-time 30 -H "x-clinic-token: $patient" -H 'x-forwarded-for: 203.0.113.9' \
  -H 'x-viewer-address: 203.0.113.9' "$SITE/api/assistant" |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["address"])' 2>/dev/null)"
real="$(curl -4 -s --max-time 30 https://checkip.amazonaws.com)"
status=200
[ -n "$real" ] && [ "$seen" = "$real" ] || status="another address"
expect 200 "region check sees the real address"
call POST /assistant/messages "$patient" '{"text":"What is the starting price of a root canal?"}'
read_json 'd["text"]' | grep -Eq '4,?500' || status="$status, without the right price"
expect 200 "chat answers from the clinic's own data"
call POST /assistant/calls "$staff"; expect 403 "only patients can start a call"
call POST /assistant/calls "$patient"; expect 201 "one-time pass for a voice call"
line="$(read_json 'd["id"]')"
call POST "/assistant/calls/$line/tools" "$patient" '{"name":"my_visits"}'; expect 200 "a call can look up visits"
call POST "/assistant/calls/$line/tools" "$patient" '{"name":"find_patient","arguments":{"name":"Arjun"}}'
[ "$(read_json '"error" in d["result"]')" = True ] || status="$status, but it looked"
expect 200 "a call cannot look up other patients"
fi

echo
if [ "$failed" = 0 ]; then echo "ALL CHECKS PASSED"; else echo "SOMETHING FAILED"; exit 1; fi
