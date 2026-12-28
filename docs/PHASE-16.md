# Phase 16: the last tests, and showing it

`infra/app/site.tf` learns the type of the film (`mp4`), and the website's files change. The API's code does not. To see
it work before merging, apply by hand as an admin user:

```bash
npm --prefix frontend ci && npm --prefix frontend run build && backend/build.sh
terraform -chdir=infra/app plan -out=phase16.tfplan
terraform -chdir=infra/app apply phase16.tfplan
site="$(terraform -chdir=infra/app output -raw site_url)"
scripts/check-site.sh "$site" && scripts/check-api.sh "$site" && scripts/check-security.sh "$site"
```

## What is new

| Part | What it does |
| --- | --- |
| The whole story as one test | One visitor signs up, books, pays, forgets the password, and becomes a doctor after the owner's yes |
| Small phones | Every screen at 320 pixels, which is also a wide screen at 400% zoom. Nothing may stick out |
| Keyboard | A visit is booked with Tab, Space and Enter alone, and the focus is always visible |
| Accessibility | Now on every tab of every role |
| One more live attack | Guessing the payment code. After 3 wrong ones even the right code is refused |
| The film | `frontend/public/demo.mp4`, on the page How it works. Fictional data, recorded on a test copy, no sound |

The film loads only when someone presses play, so the page stays light. Its story stands next to it as text, for people
who cannot see it.

## Showing it in three minutes

Run the reset first, so the numbers are fresh. Open two windows: front desk, and admin.

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | The home page | "This is a full clinic platform on AWS. It costs about nothing while nobody uses it." |
| 0:20 | Admin, Overview | "Remember the income." |
| 0:30 | Front desk, Today: Complete Priya Sharma's root canal | "One click. Now I touch nothing." |
| 0:45 | Automation | "The bill, the supplies and an order made themselves. An event starts a second function." |
| 1:10 | Log out, open as patient, Bills, Pay now | "Simulated, but the server sets the amount and checks the code. The browser is never believed." |
| 1:45 | Admin, Overview | "The income went up by itself." |
| 2:00 | Admin, Team | "Nobody can make themselves a doctor. It needs a second code and the owner's yes." |
| 2:20 | How it works | "Every change is tested, then attacked. GitHub holds no cloud key, and a person approves a release." |
| 2:45 | How it works, What it is not | "It is a demo. For real patients I would change these things first." |

Questions that often come: why no servers, why one table, what happens when two people take the same slot, what it costs.
The answers are in the README under Decisions.

## Undo

Build `main`, plan and apply it. No data changes.
