# Permissions

Demo roles are Cognito groups; a visitor's role is in our database, and only the owner can give one. The API checks the role **and** record ownership on every request;
hiding a button in the UI is never the control. Anything not listed is denied.

| Area | Patient | Staff | Accountant | Doctor | Admin |
| --- | --- | --- | --- | --- | --- |
| Services, free slots | Read | Read | Read | Read | Read, write |
| Appointments | Own: read, book, move, cancel | All: read, write | None | All: read, write | All: read, write |
| Patient contact details | Own: read, write | All: read, write | Name only, on invoices | All: read | All: read, write |
| Clinical record, dental chart | Own: read | Allergy alert only | None | All: read, write | Read |
| Prescriptions | Own: read | None | None | All: read, write | Read |
| Report files | Own: add, open samples | None | None | All: add, open samples | Open samples |
| Invoices | Own: read, pay in a simulation | Create draft, mark paid | All: read, write | Read | All: read, write |
| Expenses, payroll, reports | None | None | Read, write | None | Read, write |
| Medicine and stock | None | Read, write | Read | Read | Read, write |
| Medicine for patients | Own: on the bill | Hand over, take back | None | Give, with a prescription | Hand over, take back |
| Purchase orders | None | Draft, receive | Read | None | Draft, approve, receive |
| Staff, shifts, leave | None | Own: read, request leave | Own: read, request leave | Own: read, request leave | All: read, write |
| Requests to work here | Own: ask, take back | Own: give up the role | Own: give up the role | Own: give up the role | Demo admin: decide on samples. Owner: decide on all |
| Hiring | None | None | None | None | Read, write. Added jobs never appear on the public page |
| AI assistant | Chat, voice call | Chat | None | Chat | Chat |
| Messages from automation | Own: read | None | None | None | None |
| Automation log | None | Read | None | None | Read, run the morning work |
| Audit log | None | None | None | None | Read |

## Rules

- Visitors may use the one-click demo logins, or make an account of their own. Whoever signs up is a patient. A role
  written inside such a login is ignored.
- An own account with the authenticator app on can ask to work as front desk, doctor or accountant, never as admin. Asking
  opens nothing. Only the owner can say yes, then the person must sign in again with the app's code.
- The demo Admin is open to everyone, so it gets `403` for a real person's request. Otherwise a visitor could approve
  themselves. It decides on three fictional samples, which shows the same steps.
- The owner is an own account in the Cognito group `owner`. Only `scripts/set-owner.sh`, with an AWS admin login, can put
  an account there. The API has no permission to do it, so no bug in the API can either.
- A role ends when its owner gives it up, when the clinic's owner ends it, or at the nightly reset. It counts from the next
  click. While someone has a role or an open request, the authenticator app cannot be turned off.
- Own accounts live in a separate Cognito user pool that cannot touch the demo logins. An account works only after the
  emailed code. The app secret stays in the API, so nobody can go around the limits by talking to Cognito directly.
- The clinic's database never holds the name or email of someone who signed up. Everyone else, the AI included, sees
  "Visitor" and four characters. The nightly reset deletes accounts older than 24 hours.
- Only the owner of an own account can turn its authenticator app on or off, or delete the account, and must type the
  password again. The shared demo logins get `403`.
- A new password needs the emailed code. It ends every older session and leaves the authenticator app on.
- The browser never gets the Cognito access token. During setup and sign-in it carries a sealed ticket it cannot read.
- Signing up, asking for a code, forgetting a password and a wrong password give the same answer whether or not the address has an account.
- A patient asking for another patient's record gets `404`, so the API does not confirm it exists.
- Reading a clinical record writes an audit entry, not only changing it.
- The AI assistant runs the same API functions as the signed-in user, with that user's role and ownership checks,
  so it can never exceed that user. It changes nothing itself: a person confirms each change with a button.
- Automation runs under its own AWS role. It can write to the clinic's table and email one fixed address,
  the owner's. It never sends anything to an address that a visitor typed.
- Only the patient can pay a bill online, and only their own; another patient's bill gets `404`. The amount comes from the
  database. Online payments are simulated: no money moves, and a card number, UPI ID or bank detail is refused.
- Only a dentist gives out medicine. The price and name come from the stock list. The front desk sees what to hand over and
  whether it is paid, never the prescription.
- The front desk drafts and receives orders but cannot approve them, so one person alone cannot buy anything.
- Phone numbers, emails and dates of birth are never sent to the AI.
- Public demo logins see fictional data only, cannot manage users, and are reset nightly.
- The owner's account requires the authenticator app and is separate from the demo Admin.
- Because anyone can open the demo Admin, a job applicant's email and phone are masked before saving, and
  no API returns contact-form messages. They are deleted at the nightly reset.
- One visitor can make 300 changes, ask for 5 emailed codes, send 40 assistant messages and start 6 calls a day. The visitor is counted by a
  code that changes daily; the address itself is never stored.
- The browser gets Cognito's ID token only. It cannot change the shared demo account's password.
- Nobody can open a file that a visitor uploaded. The API checks its first bytes, never stores its name,
  accepts at most 60 files a day of up to 4 MB, and storage deletes it within two days.
