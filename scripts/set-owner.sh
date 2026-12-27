#!/bin/bash
# Appoints the owner: the only account that can approve role requests from real visitors.
# Works only with your own AWS login. The website and its API cannot do this.
#   scripts/set-owner.sh            appoint
#   scripts/set-owner.sh --remove   take it back
set -eu
cd "$(dirname "$0")/.."
export AWS_PROFILE="${AWS_PROFILE:-clinic}" AWS_REGION=ap-south-1
aws sts get-caller-identity > /dev/null || { echo "Sign in to AWS first: aws login --profile $AWS_PROFILE"; exit 1; }
POOL="$(terraform -chdir=infra/app output -raw members_pool_id)"

printf 'Email of your account on the clinic website: '
IFS= read -r EMAIL
case "$EMAIL" in
  *[!A-Za-z0-9._%+@-]* | '' | -* ) echo "This does not look like an email address. Nothing changed."; exit 1 ;;
  *@*.*) ;;
  *) echo "This does not look like an email address. Nothing changed."; exit 1 ;;
esac

ask() { aws cognito-idp "$@" --user-pool-id "$POOL" --output text; }
status="$(ask admin-get-user --username "$EMAIL" --query UserStatus 2>/dev/null)" || {
  echo "No account with this address. Create it on the website first. Nothing changed."; exit 1; }

if [ "${1:-}" = --remove ]; then
  ask admin-remove-user-from-group --username "$EMAIL" --group-name owner
  echo "  OK    no longer the owner. It counts from the next sign-in, after 30 minutes at most."
  exit 0
fi

[ "$status" = CONFIRMED ] || { echo "Confirm the email address on the website first. Nothing changed."; exit 1; }
factors="$(ask admin-get-user --username "$EMAIL" --query 'UserMFASettingList')"
case "$factors" in
  *SOFTWARE_TOKEN_MFA*) ;;
  *) echo "Turn on the authenticator app under Account first. Nothing changed."; exit 1 ;;
esac
ask admin-add-user-to-group --username "$EMAIL" --group-name owner
echo "  OK    this account is now the owner. Sign out on the website and sign in again."
echo "Owners now: $(ask list-users-in-group --group-name owner --query 'length(Users)')"
