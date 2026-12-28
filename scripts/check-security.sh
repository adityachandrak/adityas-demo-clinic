#!/bin/bash
# Tries simple attacks on the live demo and expects every one to fail. Usage: scripts/check-security.sh https://<site>
# Needs the project's AWS login, to look up addresses. It leaves one fictional job and one draft
# order in the admin dashboard until the nightly reset.
set -u
SITE="${1:?Usage: scripts/check-security.sh https://your-site}"
SITE="${SITE%/}"
HOST="${SITE#https://}"
REPORTS="https://adityas-demo-clinic-reports-ap-south-1.s3.ap-south-1.amazonaws.com"
cd "$(dirname "$0")/.." || exit 1
BUCKET="$(terraform -chdir=infra/app output -raw site_bucket)" || exit 1
DIRECT="$(terraform -chdir=infra/app output -raw api_direct_url)" || exit 1
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
failed=0

result() { # result 0|1 LABEL
  if [ "$1" = 0 ]; then echo "  OK    $2"; else echo "  FAIL  $2"; failed=1; fi
}
get() { curl -s -o "$WORK/body" -D "$WORK/head" -w '%{http_code}' --max-time 30 "$@"; }
# refused LABEL WANTED curl-arguments...
refused() {
  local label="$1" wanted="$2" status
  shift 2
  status="$(get "$@")"
  [[ " $wanted " == *" $status "* ]]; result $? "$label ($status)"
}
header() { grep -iEq "^$1: *$2" "$WORK/head"; result $? "header $1"; }
# api METHOD PATH TOKEN JSON
api() {
  get -X "$1" "$SITE/api$2" -H "x-clinic-token: $3" -H 'content-type: application/json' --data-raw "$4" \
    -H "x-amz-content-sha256: $(printf '%s' "$4" | shasum -a 256 | cut -d' ' -f1)"
}
field() { python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['$1'])" "$WORK/body" 2>/dev/null; }

echo "Connection and browser rules"
refused "plain http is sent to https" 301 "http://$HOST/"
get "$SITE/" > /dev/null
header strict-transport-security 'max-age=[0-9]{7,}'
header x-content-type-options nosniff
header x-frame-options SAMEORIGIN
header referrer-policy strict-origin
for page in index careers app about; do
  get "$SITE/$page.html" > /dev/null
  tr '\n' ' ' < "$WORK/body" | grep -q "default-src 'none'; script-src 'self'; style-src 'self'" &&
    ! grep -Eq "unsafe-inline|unsafe-eval" "$WORK/body"
  result $? "$page.html runs only our own scripts"
done

echo "Doors that must stay closed"
refused "website storage, opened directly" 403 "https://$BUCKET.s3.ap-south-1.amazonaws.com/index.html"
refused "report storage, opened directly" 403 "$REPORTS/samples/xray.pdf"
refused "list of stored reports" 403 "$REPORTS/?list-type=2"
refused "API function, around CloudFront" 403 "${DIRECT%/}/api/health"
for path in .env .git/config package.json api/openapi.json api/docs; do
  refused "/$path" "403 404" "$SITE/$path"
done

echo "What the website's files give away"
: > "$WORK/all"
for page in index careers app about; do
  curl -s --max-time 30 "$SITE/$page.html" | grep -oE '/assets/[A-Za-z0-9_.-]+\.js' >> "$WORK/all"
done
sort -u "$WORK/all" > "$WORK/files"
[ -s "$WORK/files" ]; result $? "found the scripts: $(wc -l < "$WORK/files" | tr -d ' ')"
leaks=0
while read -r file; do
  curl -s --max-time 30 "$SITE$file" | grep -Eq 'AIza[0-9A-Za-z_-]{30}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY|Demo-[0-9a-f]{8}-' && leaks=1
done < "$WORK/files"
result "$leaks" "no key or password in any script"
refused "no source map" 403 "$SITE$(head -1 "$WORK/files").map"

echo "Forged and borrowed logins"
part() { printf '%s' "$1" | base64 | tr '+/' '-_' | tr -d '=\n'; }
api POST /demo-session "" '{"role":"patient"}' > /dev/null
patient="$(field token)"
api POST /demo-session "" '{"role":"admin"}' > /dev/null
admin="$(field token)"
[ -n "$patient" ] && [ -n "$admin" ]; result $? "two demo logins to try with"
IFS=. read -r first second third <<< "$patient"
claims="$(python3 -c '
import base64, json, sys
data = json.loads(base64.urlsafe_b64decode(sys.argv[1] + "=="))
print(json.dumps({**data, "cognito:groups": ["admin"]}))' "$second")"
kid="$(python3 -c 'import base64, json, sys; print(json.loads(base64.urlsafe_b64decode(sys.argv[1] + "=="))["kid"])' "$first")"
today="$(TZ=Asia/Kolkata date +%F)"
refused "patient login changed to admin" 401 "$SITE/api/audit?date=$today" -H "x-clinic-token: $first.$(part "$claims").$third"
unsigned="$(part "{\"alg\":\"none\",\"kid\":\"$kid\"}")"
refused "login without a signature" 401 "$SITE/api/audit?date=$today" \
  -H "x-clinic-token: $unsigned.$(part "$claims")."
refused "real patient login on an admin page" 403 "$SITE/api/audit?date=$today" -H "x-clinic-token: $patient"
get "$SITE/api/services" -H 'origin: https://evil.example' > /dev/null
! grep -iq '^access-control-allow-origin' "$WORK/head"; result $? "other websites cannot read the API"
grep -iq '^cache-control: *no-store' "$WORK/head"; result $? "API answers are never stored"

echo "Making accounts"
own="$(terraform -chdir=infra/app output -raw members_client_id)" || exit 1
status="$(get "https://cognito-idp.ap-south-1.amazonaws.com/" -H 'content-type: application/x-amz-json-1.1' \
  -H 'x-amz-target: AWSCognitoIdentityProviderService.SignUp' \
  --data-raw "{\"ClientId\":\"$own\",\"Username\":\"check@example.com\",\"Password\":\"Not-a-password-1\"}")"
[ "$status" = 400 ] && grep -q NotAuthorizedException "$WORK/body"; result $? "signing up around the API ($status)"
status="$(get "https://cognito-idp.ap-south-1.amazonaws.com/" -H 'content-type: application/x-amz-json-1.1' \
  -H 'x-amz-target: AWSCognitoIdentityProviderService.ForgotPassword' \
  --data-raw "{\"ClientId\":\"$own\",\"Username\":\"check@example.com\"}")"
[ "$status" = 400 ] && grep -q NotAuthorizedException "$WORK/body"; result $? "asking for a password code around the API ($status)"
status="$(api POST /me/deletion "$patient" '{"password":"Not-a-password-1"}')"
[ "$status" = 403 ]; result $? "deleting the shared demo login ($status)"
status="$(api POST /accounts "" '{"name":"Test","email":"check@example.com","password":"Not-a-password-1","role":"admin"}')"
[ "$status" = 400 ]; result $? "signing up as an admin ($status)"

status="$(api POST /me/role-request "$admin" '{"role":"doctor"}')"
[ "$status" = 403 ]; result $? "asking for a role with a shared login ($status)"
status="$(api PATCH /role-requests/00000000000000000000000000 "$patient" '{"status":"approved"}')"
[ "$status" = 403 ]; result $? "approving a role as a patient ($status)"
get "$SITE/api/role-requests" -H "x-clinic-token: $admin" > /dev/null
real="$(python3 -c '
import json, sys
print(next((r["id"] for r in json.load(open(sys.argv[1])) if not r["sample"]), ""))' "$WORK/body")"
if [ -n "$real" ]; then
  status="$(api PATCH "/role-requests/$real" "$admin" '{"status":"approved"}')"
  [ "$status" = 403 ]; result $? "approving a real visitor as the open demo admin ($status)"
else
  echo "  --    no real request is waiting, so approving one as the demo admin was not tried"
fi

echo "Payments"
get "$SITE/api/me" -H "x-clinic-token: $patient" > /dev/null
mine="$(field patientId)"
get "$SITE/api/invoices" -H "x-clinic-token: $admin" > /dev/null
other="$(python3 -c '
import json, sys
print(next((b["id"] for b in json.load(open(sys.argv[1])) if b["patientId"] != sys.argv[2]), "0" * 26))' "$WORK/body" "$mine")"
status="$(api POST "/invoices/$other/online-payments" "$patient" '')"
[ "$status" = 404 ]; result $? "paying another patient's bill ($status)"
get "$SITE/api/invoices" -H "x-clinic-token: $patient" > /dev/null
read -r bill total <<< "$(python3 -c '
import json, sys
print(next((b["id"] + " " + str(b["totalPaise"]) for b in json.load(open(sys.argv[1])) if b["status"] != "paid"), ""))' "$WORK/body")"
if [ -n "$bill" ]; then
  status="$(api POST "/invoices/$bill/online-payments" "$patient" '{"amountPaise":1}')"
  [ "$status" = 201 ] && [ "$(field amountPaise)" = "$total" ]
  result $? "changing the amount: still $total paise ($status)"
  payment="/invoices/$bill/online-payments/$(field id)/decision"
  code="$(field demoCode)"
  wrong="$(python3 -c 'import sys; print("%06d" % ((int(sys.argv[1]) + 1) % 1000000))' "$code")"
  status="$(api POST "$payment" "$patient" "{\"approve\":true,\"method\":\"upi\",\"code\":\"$wrong\"}")"
  [ "$status" = 400 ]; result $? "paying with a wrong code ($status)"
  status="$(api POST "$payment" "$patient" '{"approve":true,"method":"upi","status":"paid"}')"
  [ "$status" = 400 ]; result $? "saying it is paid without a code ($status)"
  status="$(api POST "$payment" "$patient" '{"approve":true,"method":"card","code":"000000","cardNumber":"0000"}')"
  [ "$status" = 400 ]; result $? "a card number is not even accepted ($status)"
  # Two more wrong codes end the payment, so guessing on is pointless: even the right code comes too late.
  guess="{\"approve\":true,\"method\":\"upi\",\"code\":\"$wrong\"}"
  for _ in 1 2; do api POST "$payment" "$patient" "$guess" > /dev/null; done
  status="$(api POST "$payment" "$patient" "{\"approve\":true,\"method\":\"upi\",\"code\":\"$code\"}")"
  [ "$status" = 409 ]; result $? "guessing the code again and again: over after 3 ($status)"
else
  echo "  --    the demo patient has no open bill, so five payment attacks were not tried"
fi

echo "Stock"
for role in staff doctor; do
  api POST /demo-session "" "{\"role\":\"$role\"}" > /dev/null
  if [ "$role" = staff ]; then staff="$(field token)"; else doctor="$(field token)"; fi
done
get "$SITE/api/stock" -H "x-clinic-token: $staff" > /dev/null
item="$(python3 -c '
import json, sys
print(next(i["id"] for i in json.load(open(sys.argv[1])) if i.get("pricePaise")))' "$WORK/body")"
medicine="{\"name\":\"x\",\"dosage\":\"x\",\"days\":1,\"stockItemId\":\"$item\""
status="$(api POST "/patients/$mine/prescriptions" "$patient" "{\"medicines\":[$medicine,\"quantity\":1}]}")"
[ "$status" = 403 ]; result $? "a patient giving themselves medicine ($status)"
status="$(api POST "/patients/$mine/prescriptions" "$doctor" "{\"medicines\":[$medicine,\"quantity\":1,\"pricePaise\":1}]}")"
[ "$status" = 400 ]; result $? "setting the price of a medicine ($status)"
status="$(api POST "/patients/$mine/prescriptions" "$doctor" "{\"medicines\":[$medicine,\"quantity\":99999}]}")"
[ "$status" = 400 ]; result $? "reserving the whole shelf ($status)"
status="$(api POST /medicines/00000000000000000000000000/handover "$patient" '')"
[ "$status" = 403 ]; result $? "a patient handing over medicine ($status)"
status="$(api POST /purchase-orders "$staff" "{\"supplier\":\"check-security.sh\",\"lines\":[{\"itemId\":\"$item\",\"quantity\":1}]}")"
order="$(field id)"
status="$(api POST "/purchase-orders/$order/approval" "$staff" '')"
[ "$status" = 403 ]; result $? "the front desk approving its own order ($status)"
status="$(api POST "/purchase-orders/$order/receipt" "$staff" '{"batch":"X-1","expiry":"2099-01-01"}')"
[ "$status" = 409 ]; result $? "receiving goods nobody approved ($status)"

echo "Hostile input"
status="$(api POST /appointments "$patient" '{"doctorId":"00000000000000000000000000","serviceId":"00000000000000000000000000","start":"9999-12-31T23:59:59Z"}')"
[ "$status" = 400 ]; result $? "a date in the year 9999 ($status)"
status="$(api POST /contact "" '{"name":')"
[ "$status" = 400 ]; result $? "broken JSON ($status)"
status="$(api POST /appointments "$patient" '{"patientId":{"$ne":1},"isAdmin":true}')"
[ "$status" = 400 ]; result $? "database tricks and unknown fields ($status)"
title="Security check $(date +%s)"
status="$(api POST /jobs "$admin" "{\"title\":\"$title\",\"description\":\"Sample listing.\"}")"
get "$SITE/api/jobs" > /dev/null
[ "$status" = 201 ] && ! grep -q "$title" "$WORK/body"; result $? "a visitor cannot write on the public website"

echo
if [ "$failed" = 0 ]; then echo "ALL ATTACKS FAILED, AS THEY SHOULD"; else echo "SOMETHING IS OPEN"; exit 1; fi
