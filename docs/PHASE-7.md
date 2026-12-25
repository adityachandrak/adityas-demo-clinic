# Phase 7: automation

From the project folder, signed in as an admin user:

```bash
npm --prefix frontend ci
npm --prefix frontend run build
backend/build.sh
cd infra/app
terraform plan -out=phase7.tfplan   # 11 to add, 4 to change, 4 to destroy (the unused queue, its policy and target, one old site file)
terraform apply phase7.tfplan
cd ../..
scripts/check-site.sh "$(terraform -chdir=infra/app output -raw site_url)"
scripts/check-api.sh "$(terraform -chdir=infra/app output -raw site_url)"     # 46 live checks
```

To stop the daily email, add `daily_email = false` to `infra/app/terraform.tfvars` and apply again.

## How it works

```
API  -> EventBridge ("appointment.booked") -> worker Lambda -> DynamoDB (message, bill, order, log line)
08:31 India time -> EventBridge schedule   -> worker Lambda -> reminders, draft orders, email to the owner
failed three times -> SQS -> alarm email
```

| Event | Result |
| --- | --- |
| Visit booked, moved, cancelled, missed | Message to the patient |
| Booked time cancelled | Offer to the first person on the waitlist |
| Visit completed | Draft bill and a thank-you |
| Bill paid | Receipt |
| Stock falls to its reorder level | Draft purchase order; an admin approves it |
| Every morning | Reminders for tomorrow, bills open for a week, low stock, summary email |

## Design notes

- **Each event counts once.** AWS may deliver an event twice. The result and a marker for that event are saved in
  one transaction, so the second delivery changes nothing.
- **A failed automation never blocks a booking.** The API announces after saving, and only logs a failure to announce.
- **No email to visitors.** Anyone can type any address into a public demo, so messages stay on the patient's page.
  The worker's role can publish to one topic only, the owner's alert address.
- **Money and orders stay with people.** Automation only drafts them.
- **No idle cost.** EventBridge starts the worker directly. A queue in front of it would be polled all day.
