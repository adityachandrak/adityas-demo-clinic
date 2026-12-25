#!/bin/bash
# Finds out which address the clinic's region check sees. Changes nothing and does not use Gemini.
SITE="${1:?Usage: scripts/check-region.sh https://your-site}"
SITE="${SITE%/}"
FALSE=203.0.113.9
body='{"role":"patient"}'
sum="$(printf '%s' "$body" | shasum -a 256 | cut -d' ' -f1)"
token="$(curl -s --max-time 30 -X POST "$SITE/api/demo-session" -H 'content-type: application/json' \
  -H "x-amz-content-sha256: $sum" --data-raw "$body" |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')"
[ -n "$token" ] || { echo "Could not sign in."; exit 1; }

# seen 4|6 [HEADER] -> the address our API reports
seen() {
  local args=("-$1" -s --max-time 30 -H "x-clinic-token: $token")
  if [ -n "${2:-}" ]; then args+=(-H "x-forwarded-for: $2" -H "x-viewer-address: $2"); fi
  curl "${args[@]}" "$SITE/api/assistant" |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["address"])' 2>/dev/null
}
# Only the first part is shown, enough to compare.
short() { if [ -z "$1" ]; then echo none; elif [ "$1" = "$FALSE" ]; then echo "THE FALSE ONE"; else echo "$1" | cut -c1-9; fi; }

for kind in 4 6; do
  plain="$(seen $kind)"; again="$(seen $kind)"; tricked="$(seen $kind "$FALSE")"
  echo "IPv$kind  plain: $(short "$plain")  again: $(short "$again")  with a false header: $(short "$tricked")"
  if [ -z "$tricked" ]; then echo "      no IPv$kind here"
  elif [ "$tricked" = "$FALSE" ]; then echo "      RESULT: the false address was believed"
  else echo "      RESULT: the false address was ignored"; fi
done
echo "Outside view, IPv4: $(short "$(curl -4 -s --max-time 30 https://checkip.amazonaws.com)") $(short "$(curl -4 -s --max-time 30 https://checkip.amazonaws.com)")"
