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
| Day list | `DAY#<date>` | `<start>#<appointment id>` | | |
| Waitlist entry | `WAIT#<date>` | `<patient id>#<service id>` | | |
| Invoice | `INVOICE#<id>` | `META` | `INVOICES#<yyyy-mm>` | `<date>#<id>` |
| Simulated payment | `PAYMENT#<id>` | `META`: invoice, amount, code, tries left; deleted after a day | | |
| Expense | `EXPENSES#<yyyy-mm>` | `<date>#<id>` | | |
| Patient's invoice | `PATIENT#<id>` | `INV#<time>#<invoice id>` | | |
| Stock item | `STOCK#<id>` | `META`: quantity, of which `reserved`, price if patients may get it | `STOCK` | `<name>#<id>` |
| Stock batch | `STOCK#<id>` | `BATCH#<batch>`: quantity, reserved, expiry | | |
| Medicine for a patient | `MEDICINE#<id>` | `META`: batches, bill, status, `takenAt` | `MEDICINES` | `<id>` |
| Purchase order | `PO#<id>` | `META` | `POS` | `<id>` |
| Service, doctor | `SERVICES`, `DOCTORS` | `<id>`; a service lists its `supplies` | | |
| Staff member | `STAFF#<id>` | `PROFILE` | `STAFF` | `<name>#<id>` |
| Shift | `STAFF#<id>` | `SHIFT#<date>` | `ROSTER#<date>` | `<staff id>` |
| Request to work here | `ROLE#<id>` | `META`: alias, role, status, `sample` | `ROLES` | `<id>` |
| Leave request | `STAFF#<id>` | `LEAVE#<id>` | `LEAVES` | `<id>` |
| Job | `JOB#<id>` | `META` | `JOBS` | `open#<id>`, or `visitor#<id>` if added in the demo |
| Application | `JOB#<id>` | `APP#<id>` | | |
| Contact message | `CONTACT#<date>` | `<id>` | | |
| Report | `PATIENT#<id>` | `REPORT#<time>#<id>` | | |
| Upload in progress | `PATIENT#<id>` | `UPLOAD#<id>` | | |
| Uploads, AI messages, AI calls today | `COUNT#<date>` | `UPLOADS`, `MESSAGES`, `CALLS`, `MORNINGS`, `EMAILS` (its day starts at 09:00 UTC, like Cognito's); for one visitor `CHANGES#<code>`, `CODES#<code>`, `OWN-MESSAGES#<code>`, `OWN-CALLS#<code>` | | |
| Message to a patient | `PATIENT#<id>` | `MSG#<time>#<id>` | | |
| Automation log | `FEED#<date>` | `<time>#<id>` | | |
| Event already handled | `DONE#<key>` | `META` | | |
| AI conversation | `CHAT#<id>` | `META` | | |
| Change waiting for Confirm | `ACTION#<id>` | `META` | | |
| Voice call | `CALL#<id>` | `META` | | |
| Login link | `USER#<Cognito id>` | `LINK`, with `member` for a visitor's own account, `since` once its password was replaced or a role was given, `request` for the newest request, and `role` and `staffId` once approved | | |
| Audit entry | `AUDIT#<date>` | `<time>#<id>` | | |

## Two people can never get the same slot

The day is divided into 30-minute slots. Booking is one `TransactWriteItems` call:

1. Put one slot lock per 30 minutes needed, each with `attribute_not_exists(PK)`.
2. Put the appointment.

If any lock exists, DynamoDB rejects the whole transaction and the API returns `409`.
Cancelling deletes the locks and updates the appointment in one transaction. Moving an
appointment takes the new locks and releases the old ones together.

A doctor's taken times are a single query on `DOCTOR#<id>#<date>`; the clinic's whole day is a query
on `DAY#<date>`, followed by one batch read of the appointments.

## A bill can never be paid twice

Paying updates the payment, the invoice and the audit log in one transaction, and only while the invoice still has the
status that was read. If the front desk marks it as paid at the same moment, the first one wins and the other gets `409`.

## Stock never drifts from the bills

- An item carries a `version`. Every change reads the item and its batches, and saves only if the version is the same.
- A prescription, its reservation and the line on the bill are one transaction. So are giving it back and taking it off
  the bill, which also needs the bill to be unpaid. A payment at the same moment wins or loses as a whole.
- Supplies leave the stock together with the draft bill of the visit and a `DONE` marker, so an event that AWS delivers
  twice counts once.

## Conventions

- Money is stored as integer paise, never as a decimal.
- Times are stored in UTC, ISO 8601. The API and slots use Asia/Kolkata.
- Teeth use the FDI two-digit numbering used in India (11 to 48).
- IDs are random (ULID), so they cannot be guessed by counting.
- Names on the index make prefix search cheap for a demo-sized clinic. A real clinic would need a search service.
