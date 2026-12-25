#!/bin/bash
# Checks a Gemini API key with Google, then stores it encrypted in AWS Parameter Store.
# The key is typed invisibly. It is never shown, never saved on this computer and never
# visible in the shell history or the list of running programs.
set -eu
PROFILE="${AWS_PROFILE:-clinic}"
NAME=/adityas-demo-clinic/gemini-api-key
HOST=https://generativelanguage.googleapis.com/v1beta

printf 'Paste the Gemini API key and press Enter (nothing will appear): '
IFS= read -rs KEY
echo
KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"
case "$KEY" in
  '') echo "No key was pasted. Nothing changed."; exit 1 ;;
  *[!A-Za-z0-9._-]*) echo "This does not look like a Gemini key. Nothing changed."; exit 1 ;;
esac

# ask PATH [JSON] -> prints the HTTP status. The key goes in through a pipe, not as an argument.
ask() {
  local args=(-s -o /dev/null -w '%{http_code}' --max-time 30 -H 'content-type: application/json')
  if [ $# -gt 1 ]; then args+=(-d "$2"); fi
  printf 'header = "x-goog-api-key: %s"\n' "$KEY" | curl -K - "${args[@]}" "$HOST/$1"
}
hello='{"contents":[{"role":"user","parts":[{"text":"Reply with OK"}]}]}'
works=no
for model in gemini-3.8-flash gemini-3.5-flash-lite; do
  status="$(ask "models/$model:generateContent" "$hello" || true)"
  if [ "$status" = 200 ]; then echo "  OK    $model answers"; works=yes; else echo "  WARN  $model answered $status"; fi
done
status="$(ask auth_tokens '{"uses":1,"bidiGenerateContentSetup":{"model":"models/gemini-3.8-live"}}' || true)"
if [ "$status" = 200 ]; then echo "  OK    voice calls are allowed"; else echo "  WARN  voice calls answered $status"; fi
if [ "$works" = no ]; then echo "Google did not accept this key. Nothing was stored."; exit 1; fi

version="$(printf '%s' "$KEY" | aws ssm put-parameter --name "$NAME" --type SecureString --overwrite \
  --value file:///dev/stdin --region ap-south-1 --profile "$PROFILE" --query Version --output text)"
echo "  OK    stored encrypted in AWS, version $version"
