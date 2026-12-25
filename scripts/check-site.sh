#!/bin/bash
# Opens every page and file of the live website. Usage: scripts/check-site.sh https://<site>
set -u
SITE="${1:?Usage: scripts/check-site.sh https://your-site}"
SITE="${SITE%/}"
failed=0

# expect STATUS PATH
expect() {
  local status
  status="$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$SITE$2")"
  if [ "$status" = "$1" ]; then
    echo "  OK    $2"
  else
    echo "  FAIL  $2 (expected $1, got $status)"
    failed=1
  fi
}

cd "$(dirname "$0")/../frontend/dist" || { echo "Run npm --prefix frontend run build first."; exit 1; }
files="$(find . -type f ! -name .DS_Store | sed 's/^\.//' | sort)"
expect 200 /
for file in $files; do expect 200 "$file"; done

# The live page must be the one built here, not an older copy.
if curl -s --max-time 30 "$SITE/" | cmp -s - index.html; then
  echo "  OK    the home page is the new version"
else
  echo "  FAIL  the home page is still an older version"
  failed=1
fi
expect 403 /does-not-exist.html

echo
if [ "$failed" = 0 ]; then echo "ALL CHECKS PASSED"; else echo "SOMETHING FAILED"; exit 1; fi
