# Phase 15: stock that follows by itself

Only code changes, so the release robot could do it. To see it work before merging, apply by hand as an admin user:

```bash
npm --prefix frontend ci && npm --prefix frontend run build && backend/build.sh
terraform -chdir=infra/app plan -out=phase15.tfplan
terraform -chdir=infra/app apply phase15.tfplan
site="$(terraform -chdir=infra/app output -raw site_url)"
reset() { aws lambda invoke --function-name "$(terraform -chdir=infra/app output -raw reset_function)" \
  --region ap-south-1 --cli-read-timeout 900 /dev/stdout; }
reset     # the new stock list, prices and the visit in the chair
scripts/check-site.sh "$site" && scripts/check-api.sh "$site" && scripts/check-security.sh "$site"
reset     # the scripts leave a bill and a draft order behind
```

## What moves when

| When | What happens |
| --- | --- |
| A visit is completed | Its supplies leave the stock, earliest expiry first, together with the draft bill |
| Something falls to its reorder level | An order is drafted. An admin approves it |
| The goods arrive | The front desk presses Received, and the stock goes up |
| A dentist only prescribes a medicine | Nothing. The patient buys it elsewhere |
| A dentist gives a medicine from our stock | It is reserved, joins today's open bill, and appears at the front desk |
| The bill is paid, online or at the desk | The medicine leaves the stock for good |
| The patient does not want it | The front desk presses Not wanted: back on the shelf and off the bill |
| Not collected and not paid for 24 hours | The morning work does the same by itself |
| Handed over but not paid | It stays under Unpaid medicine until the bill is paid |

## Decisions

| Choice | Why |
| --- | --- |
| Reserved is not gone | The shelf still holds it, but nobody else can get it. Low stock counts only what is free |
| Supplies do not wait for the payment | They are used up when the visit ends |
| Too little stock never stops a visit | The patient was treated. A warning asks someone to count |
| Expired stock can only be thrown away | Neither the automation nor a person can use or give it |
| The payment does not wait for the stock | The worker follows a second later. If its event is lost, the morning work makes it good |
| No new AWS permissions | The API and the worker already may write these rows |

## Easy to change

- What each treatment uses: `SUPPLIES` and `ALWAYS` in `backend/app/seed.py`. Prices: `STOCK`, same file.
- How long medicine waits: `RELEASE_AFTER` in `backend/app/medicine.py`.

The demo starts fresh every night, so nothing a visitor reserves gets 24 hours old. The reset therefore adds one medicine
from yesterday: press "Run the morning work now" under Automation as Admin and watch it go back.

## Undo

Before merging: build `main`, plan and apply it, then run the reset, because the old code does not know what is reserved.
