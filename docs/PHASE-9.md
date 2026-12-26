# Phase 9: testing and security

Signed in as an admin user, before merging:

```bash
npm --prefix frontend ci && npm --prefix frontend run build && backend/build.sh
terraform -chdir=infra/app plan -out=phase9.tfplan
terraform -chdir=infra/app apply phase9.tfplan
site="$(terraform -chdir=infra/app output -raw site_url)"
scripts/check-site.sh "$site" && scripts/check-api.sh "$site"
scripts/check-security.sh "$site"     # attacks on the live site; all must fail
scripts/breaker.sh test               # switches the API off and on again, about a minute
scripts/setup-github.sh               # two more required checks, and GitHub's own scanners
```

## What the tests found, and what changed

| Found by | Problem | Now |
| --- | --- | --- |
| Reading the code as an attacker | The demo admin could put any text on the public Careers page | Visitors' jobs show only inside the admin dashboard |
| Reading the code as an attacker | One visitor could use up the day's free AI for everyone | A daily share for each visitor |
| Working out the worst bill | A flood for a whole month could pass the free compute | The cost breaker |
| Hostile input | Dates in the year 9999 caused a server error and an alarm email | Refused with a clear message |
| Hostile input | A phone number could hold digits of another script | Only 0 to 9 |
| axe | Spoken names of some buttons did not match what they show | Names come from the visible text |
| Browser tests, run in the evening | The booking form opened on a day with no times left | It opens on the next day |
| zizmor | New library versions were taken on the day of release | Dependabot waits a week |

## Tests

| Where | What |
| --- | --- |
| `backend/tests` | The API end to end with a pretend AWS, and every attack that ever worked |
| `backend/tests/fuzz.py` | Made-up requests for every operation. No server error, and no status the contract does not name |
| `e2e` | A real browser on a desktop and a phone screen, with the WCAG 2.2 AA rules a machine can judge |
| `scripts/check-*.sh` | The live site, after every release |

```bash
python3 -m pip install -r backend/requirements-fuzz.txt
python3 -m unittest discover -s backend/tests && python3 backend/tests/fuzz.py 200
cd e2e && npm ci && npx playwright install chromium && npm test
```

## The cost breaker

An alarm adds up the API's running time over the last 24 hours. At 12,500 seconds, about a thirtieth of the month's
free allowance, it starts a tiny function that allows the API no parallel runs, and emails the owner. The website stays
up and AWS refuses API requests before they cost anything. Next day: `scripts/breaker.sh on`. On the same day the alarm
is still on, so it would not trip a second time.

## Left out on purpose

Policy scanners also ask for customer-managed encryption keys, a year of logs, replication to a second region and
private networks. Each costs money every month and protects data that a demo with fictional records does not have.
