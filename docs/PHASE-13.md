# Phase 13: asking to work at the clinic

Permissions change again, which the release robot refuses on purpose. So apply by hand, as an admin user, before merging:

```bash
npm --prefix frontend ci && npm --prefix frontend run build && backend/build.sh
terraform -chdir=infra/app plan -out=phase13.tfplan
terraform -chdir=infra/app apply phase13.tfplan
site="$(terraform -chdir=infra/app output -raw site_url)"
aws lambda invoke --function-name "$(terraform -chdir=infra/app output -raw reset_function)" \
  --region ap-south-1 --cli-read-timeout 900 /dev/stdout     # adds the sample requests
scripts/check-site.sh "$site" && scripts/check-api.sh "$site" && scripts/check-security.sh "$site"
```

Then make an account on the website, turn on the authenticator app, and run `scripts/set-owner.sh`.

## How it works

1. **Ask.** An own account with the app on sends `POST /me/role-request`: front desk, doctor or accountant. It stays a patient.
2. **Decide.** The owner sees it under Team and gets an email, 5 a day at most. `PATCH /role-requests/{id}` approves,
   declines, or later ends it.
3. **Work.** Approval ends the old sessions. The next sign-in needs the app's code and opens the role's screens. The
   person is on the team list under their alias, so shifts and leave work too.
4. **Stop.** Giving the role up, the owner ending it, or the nightly reset makes the account a patient again.

## Decisions

| Choice | Why |
| --- | --- |
| The demo admin cannot approve real people | Everyone can open it, so everyone could approve themselves |
| Three fictional samples | The demo admin can still show the whole step |
| The owner is appointed by a script with an AWS login | There is no button, address or API permission that could be misused |
| The role is in our database, not in the login | A decision counts at the next click, not when the login expires |
| Nobody can ask to be an admin | There is one owner |
| No message with a request | The demo admin is public, so it would be a place to write to strangers |

## Undo

`scripts/set-owner.sh --remove` takes the owner back. To undo the phase before merging: build `main`, plan and apply it.
Everyone with a role is a patient again at once.
