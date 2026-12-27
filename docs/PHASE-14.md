# Phase 14: Pay now, simulated

Only code changes, so the release robot could do it. To see it work before merging, apply by hand as an admin user:

```bash
npm --prefix frontend ci && npm --prefix frontend run build && backend/build.sh
terraform -chdir=infra/app plan -out=phase14.tfplan
terraform -chdir=infra/app apply phase14.tfplan
site="$(terraform -chdir=infra/app output -raw site_url)"
aws lambda invoke --function-name "$(terraform -chdir=infra/app output -raw reset_function)" \
  --region ap-south-1 --cli-read-timeout 900 /dev/stdout     # gives the demo patient three open bills
scripts/check-site.sh "$site" && scripts/check-api.sh "$site" && scripts/check-security.sh "$site"
```

## How a bill gets paid

1. **Start.** The patient opens a bill with Pay now and picks UPI, card or netbanking, each with made-up details.
   `POST /invoices/{id}/online-payments` reads the amount from our database. The browser sends no amount.
2. **Approve.** A real bank would send a code to the phone. The demo shows it on the page. Three wrong codes, ten minutes
   or Decline end the payment, and the bill stays open.
3. **Paid.** The payment, the bill and the audit entry change in one transaction. If the front desk presses Mark paid at
   the same moment, only the first one counts.
4. **Everything else.** `invoice.paid` starts the usual message and receipt. Bills and Overview look again every 30 seconds
   and whenever someone returns to the tab, so income and unpaid totals follow by themselves.

## Decisions

| Choice | Why |
| --- | --- |
| A simulation, not a payment company | Even a test account there asks for a tax number and business details, which a demo should not need |
| No field for a card, UPI ID or bank | Nobody can type a real one by mistake. The API refuses such fields too |
| The code is shown on the page | It shows the step without sending anything. It is not a security control here, and the page says so |
| The amount and "paid" are decided by the server | This is where real shops get attacked, so it works as it would with real money |
| No new AWS permissions | The API already may write bills |

## With a real payment company

The bank step would move to the company's page, and the server would believe only its signed answer, checked again with
the company. The amount, the single transaction and everything after `invoice.paid` would stay as they are.

## Undo

Before merging: build `main`, plan and apply it. The front desk can always mark bills as paid.
