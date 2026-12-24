# Data model

One DynamoDB table, `clinic`, with provisioned capacity inside the always-free limit
(25 read and 25 write units shared by the table and its index).

Keys: `PK`, `SK`. One index, `GSI1` (`GSI1PK`, `GSI1SK`). Expiry attribute: `ttl`.

| Entity | PK | SK | GSI1PK | GSI1SK |
| --- | --- | --- | --- | --- |
| Patient | `PATIENT#<id>` | `PROFILE` | `PATIENTS` | `<name>#<id>` |
| Clinical note | `PATIENT#<id>` | `NOTE#<time>#<id>` | | |
| Tooth status | `PATIENT#<id>` | `TOOTH#<11-48>` | | |
| Prescription | `PATIENT#<id>` | `RX#<time>#<id>` | | |
| Appointment | `APPT#<id>` | `META` | `PATIENT#<id>#APPTS` | `<start>` |
| Slot lock | `DOCTOR#<id>#<date>` | `SLOT#<HH:MM>` | | |
| Waitlist entry | `WAIT#<date>` | `<created>#<id>` | | |
| Invoice | `INVOICE#<id>` | `META` | `INVOICES#<yyyy-mm>` | `<date>#<id>` |
| Expense | `EXPENSES#<yyyy-mm>` | `<date>#<id>` | | |
| Stock item | `STOCK#<id>` | `META` | `STOCK` | `<name>` |
| Stock batch | `STOCK#<id>` | `BATCH#<id>` | `EXPIRY` | `<date>#<id>` |
| Purchase order | `PO#<id>` | `META` | `POS` | `<status>#<date>` |
| Staff member | `STAFF#<id>` | `PROFILE` | `STAFF` | `<name>` |
| Shift, leave | `STAFF#<id>` | `SHIFT#<date>`, `LEAVE#<date>` | `ROSTER#<date>` | `<staff id>` |
| Job, application | `JOB#<id>` | `META`, `APP#<id>` | `JOBS` | `<status>#<date>` |
| Audit entry | `AUDIT#<date>` | `<time>#<id>` | | |

## Two people can never get the same slot

The day is divided into 30-minute slots. Booking is one `TransactWriteItems` call:

1. Put one slot lock per 30 minutes needed, each with `attribute_not_exists(PK)`.
2. Put the appointment.

If any lock exists, DynamoDB rejects the whole transaction and the API returns `409`.
Cancelling deletes the locks and updates the appointment in one transaction. Moving an
appointment takes the new locks and releases the old ones together.

A day's schedule for one doctor is a single query on `DOCTOR#<id>#<date>`; each lock carries
the appointment ID, patient name and service.

## Conventions

- Money is stored as integer paise, never as a decimal.
- Times are stored in UTC, ISO 8601. The API and slots use Asia/Kolkata.
- Teeth use the FDI two-digit numbering used in India (11 to 48).
- IDs are random (ULID), so they cannot be guessed by counting.
- Names on the index make prefix search cheap for a demo-sized clinic. A real clinic would need a search service.
