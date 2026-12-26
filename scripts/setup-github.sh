#!/bin/bash
# Prepares GitHub for automatic releases. Safe to run again. Needs `gh auth login` as the repository's owner,
# and both Terraform stacks applied.
set -eu
cd "$(dirname "$0")/.."
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
OWNER_ID="$(gh api "repos/$REPO" --jq .owner.id)"
say() { echo "  OK    $1"; }

out() { terraform -chdir=infra/bootstrap output -raw "$1"; }
gh variable set AWS_REGION --body "$(out aws_region)" > /dev/null
gh variable set AWS_DEPLOY_ROLE_ARN --body "$(out deploy_role_arn)" > /dev/null
gh variable set AWS_READ_ROLE_ARN --body "$(out read_role_arn)" > /dev/null
gh variable set STATE_BUCKET --body "$(out state_bucket)" > /dev/null
say "addresses of the AWS roles (not secrets)"

# The alarm address is private, so it is a secret: GitHub hides it in every log.
echo 'var.alert_email' | terraform -chdir=infra/app console | tr -d '"\n' | gh secret set ALERT_EMAIL > /dev/null
say "alarm address, as a secret"

gh api -X PUT "repos/$REPO/environments/production" --input - > /dev/null <<JSON
{"prevent_self_review": false,
 "reviewers": [{"type": "User", "id": $OWNER_ID}],
 "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
JSON
policies="repos/$REPO/environments/production/deployment-branch-policies"
if ! gh api "$policies" --jq '.branch_policies[].name' | grep -qx main; then
  gh api -X POST "$policies" -f name=main > /dev/null
fi
say "releases wait for your approval, and only main can release"

rules='{"name": "main", "target": "branch", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
 "rules": [{"type": "deletion"}, {"type": "non_fast_forward"},
  {"type": "pull_request", "parameters": {"required_approving_review_count": 0, "dismiss_stale_reviews_on_push": false,
   "require_code_owner_review": false, "require_last_push_approval": false, "required_review_thread_resolution": false}},
  {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": false,
   "required_status_checks": [{"context": "terraform"}, {"context": "backend"}, {"context": "frontend"},
    {"context": "api-contract"}, {"context": "secret-scan"}, {"context": "kubernetes"}]}}]}'
id="$(gh api "repos/$REPO/rulesets" --jq '.[] | select(.name == "main") | .id')"
if [ -n "$id" ]; then
  printf '%s' "$rules" | gh api -X PUT "repos/$REPO/rulesets/$id" --input - > /dev/null
else
  printf '%s' "$rules" | gh api -X POST "repos/$REPO/rulesets" --input - > /dev/null
fi
say "main changes only through a pull request with green checks"
echo
echo "GITHUB IS READY"
