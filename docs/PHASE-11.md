# Phase 11: visitors' own accounts

Sign-in and permissions change, which the release robot refuses on purpose. So apply by hand, as an admin user, before
merging:

```bash
npm --prefix frontend ci && npm --prefix frontend run build && backend/build.sh
terraform -chdir=infra/app plan -out=phase11.tfplan
terraform -chdir=infra/app apply phase11.tfplan
site="$(terraform -chdir=infra/app output -raw site_url)"
scripts/check-site.sh "$site" && scripts/check-api.sh "$site" && scripts/check-security.sh "$site"
```

Then sign up once from a phone with a real address. No script can read that email.

## How it works

1. `POST /accounts` hands the name, address and password to Cognito, which emails a 6-digit code.
2. `POST /accounts/confirmation` proves the address. `POST /accounts/codes` sends another code.
3. `POST /sessions` signs in. The first time, it makes a patient record under an alias and one sample bill.

## Decisions

| Choice | Why |
| --- | --- |
| A second user pool | The five shared demo logins keep working, whatever happens to this one |
| Through the API, not straight from the browser | The free limit is 50 emails a day for the whole AWS account, so each one is counted before it is sent |
| 40 emails a day, 5 for each visitor | Leaves room for emails that Cognito counts and we do not |
| Every account is a patient | Other roles need an approval, which is phase 13 |
| An alias in the database | Anyone can open the demo admin |
| Accounts older than 24 hours are deleted at night | A demo has no reason to keep an address |

## Undo

Before merging: build `main`, plan and apply it. That removes the second user pool and every account in it, and
nothing else.
