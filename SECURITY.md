# Security

## Report a problem

Use **Security > Report a vulnerability** on this repository. It reaches the owner privately. Please do not open a
public issue, and please test gently: this is a small demo that others are using.

Everything in the demo is fictional. If you find real personal details in it, please report that too.

## What could go wrong, and what stops it

| Threat | Control | Tested by |
| --- | --- | --- |
| Someone changes their role in the login token | Signature, issuer, audience, expiry and type are checked on every request | `test_security.py`, `check-security.sh` |
| Someone signs up with another person's address | Nothing works without the emailed code, and signing up again replaces an unconfirmed password | `test_accounts.py` |
| Sign-up is used to send spam or to use up the free emails | 5 codes a day for each visitor, 40 for everyone, and Cognito refuses sign-ups without the API's secret | `test_accounts.py`, `check-security.sh` |
| Someone learns an own account's password | An authenticator app can be turned on; a wrong or used code is refused, and a new password does not switch the app off | `test_accounts.py`, `clinic.spec.js` |
| A thief is still signed in after the owner changes the password | A new password ends every older session | `test_accounts.py` |
| Someone finds a signed-in browser | Turning the app on or off, and deleting the account, ask for the password again | `test_accounts.py` |
| Someone opens the demo admin and approves their own request | The open demo admin can decide on samples only. Real requests need the owner, whom only an AWS admin can appoint | `test_roles.py`, `clinic.spec.js` |
| An approved account is taken over | The role needs the authenticator app, which stays on, and the first session with the role starts with its code. It ends at night | `test_roles.py` |
| Someone signs up as staff or admin | Every new account is a patient; unknown fields are refused | `test_accounts.py`, `check-security.sh` |
| The open demo admin reads visitors' names and emails | The database holds only an alias | `test_accounts.py` |
| A patient opens another patient's record | Ownership check; the answer is 404, so it does not confirm the record exists | `test_api.py`, `check-api.sh` |
| A visitor writes on the public website | Jobs added in the demo stay inside the admin dashboard | `test_security.py`, `clinic.spec.js`, `check-security.sh` |
| One visitor uses up the demo or the free AI | A daily share for each visitor, and a daily cap for everyone | `test_security.py`, `test_assistant.py` |
| A flood of requests costs money | Hard database capacity, and a breaker that switches the API off before the free compute ends | `scripts/breaker.sh test` |
| Someone pays less by changing the amount | The amount comes from the database | `test_payments.py`, `check-security.sh` |
| Someone gets a bill paid without paying, or with another bill's payment | A payment belongs to one bill and one patient, needs its code, and ends after 3 wrong ones or 10 minutes, even for the right code | `test_payments.py`, `check-security.sh` |
| One bill counts twice in the income | One transaction that only the first can win | `test_payments.py` |
| Medicine leaves the shelf without a bill, or one unit is promised twice | The reservation, the bill and the prescription are one transaction, and every stock change checks a version | `test_stock.py`, `check-security.sh` |
| A visitor types a real card number | There is no field for it, and the API refuses it | `test_payments.py`, `clinic.spec.js`, `check-security.sh` |
| The AI is talked into something | It has the user's own rights, changes nothing itself, and a person confirms every change | `test_assistant.py` |
| Script injected into a page | React escapes text; a strict content policy allows only our own files | `check-security.sh` |
| Going around CloudFront | Storage is private and the API accepts only signed CloudFront requests | `check-security.sh` |
| A harmful file is uploaded | Type and size fixed in advance, first bytes checked, nobody can open it, deleted within two days | `test_api.py`, `check-api.sh` |
| A stolen cloud key | None exists: GitHub gets access for an hour at most, and releases wait for approval | [PHASE-8.md](docs/PHASE-8.md) |
| A key is committed by mistake | gitleaks on every pull request, and GitHub blocks the push | CI |
| A library or workflow has a known hole | npm audit, pip-audit, zizmor, CodeQL, Dependabot with a week's wait | CI |

## Known limits

- **Demo logins are public on purpose.** Anyone can be the demo admin, so visitors can see and change each other's
  fictional entries until the nightly reset. A real clinic would close them and keep only personal logins with a second factor.
- **A second factor is a choice for patients.** The owner and everyone with a role must have it. Patient accounts hold no real data and are deleted within two days.
  Whoever loses the phone with the authenticator app cannot sign in; the account goes at night, or a new one can be made
  with another address.
- **Deleting an account** keeps an audit entry with ids only. AI chats end after a day, and uploads within two days.
- **Payments are simulated.** No money moves, and the page itself shows the code that a bank would send. Real payments
  would need a licensed payment company and its signed answers.
- **Older TLS versions** cannot be refused on a shared `cloudfront.net` address. That needs an own domain.
- **The daily share** follows the network address, so people behind one shared address also share it.
- **After the breaker trips**, bookings and logins stop until the owner switches the API on again. The pages stay up.
- This is a portfolio demo. It has not been audited for real medical data and must not hold any.
