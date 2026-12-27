# Phase 12: forgot password, authenticator app, delete my account

Sign-in and permissions change again, which the release robot refuses on purpose. So apply by hand, as an admin user,
before merging:

```bash
npm --prefix frontend ci && npm --prefix frontend run build && backend/build.sh
terraform -chdir=infra/app plan -out=phase12.tfplan
terraform -chdir=infra/app apply phase12.tfplan
site="$(terraform -chdir=infra/app output -raw site_url)"
scripts/check-site.sh "$site" && scripts/check-api.sh "$site" && scripts/check-security.sh "$site"
```

Then try all three once from a phone. No script can read the email or the authenticator app.

## How it works

1. **Forgot password.** `POST /accounts/password-codes` emails a code, `POST /accounts/password` trades it for a new
   password. Sessions from before the change end at once.
2. **Authenticator app.** `POST /me/authenticator` gives a key, which the page draws as a QR code. `PUT` with a code from
   the app turns it on. From then on `POST /sessions` answers `202` with a ticket, and `POST /sessions/code` finishes.
3. **Delete my account.** `POST /me/deletion` removes the login, visits, bills, messages and record, and frees the times.

## Decisions

| Choice | Why |
| --- | --- |
| An authenticator app, not a code by SMS or email | SMS costs money. An emailed code would arrive in the same mailbox that resets the password, and Cognito does not allow that |
| Optional | The demo should stay easy to try |
| The QR code is drawn in the browser | The key must not reach any other service |
| A sealed ticket instead of Cognito's tokens | With the access token, a script in the page could change the account itself |
| The password again for every setting | A session left open on a shared computer is not enough |
| A visitor's bills are deleted too | It is a demo. A real clinic must keep bills and records for years |

## Undo

Before merging: build `main`, plan and apply it. Accounts stay. For anyone who turned on the app, sign-in then fails until
the nightly reset deletes the account.
