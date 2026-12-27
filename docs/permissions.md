# Permissions

Roles are Cognito groups. The API checks the role **and** record ownership on every request;
hiding a button in the UI is never the control. Anything not listed is denied.

| Area | Patient | Staff | Accountant | Doctor | Admin |
| --- | --- | --- | --- | --- | --- |
| Services, free slots | Read | Read | Read | Read | Read, write |
| Appointments | Own: read, book, move, cancel | All: read, write | None | All: read, write | All: read, write |
| Patient contact details | Own: read, write | All: read, write | Name only, on invoices | All: read | All: read, write |
| Clinical record, dental chart | Own: read | Allergy alert only | None | All: read, write | Read |
| Prescriptions | Own: read | None | None | All: read, write | Read |
| Report files | Own: add, open samples | None | None | All: add, open samples | Open samples |
| Invoices | Own: read | Create draft, mark paid | All: read, write | Read | All: read, write |
| Expenses, payroll, reports | None | None | Read, write | None | Read, write |
| Medicine and stock | None | Read, write | Read | Read | Read, write |
| Purchase orders | None | Draft | Read | None | Approve |
| Staff, shifts, leave | None | Own: read, request leave | Own: read, request leave | Own: read, request leave | All: read, write |
| Hiring | None | None | None | None | Read, write. Added jobs never appear on the public page |
| AI assistant | Chat, voice call | Chat | None | Chat | Chat |
| Messages from automation | Own: read | None | None | None | None |
| Automation log | None | Read | None | None | Read, run the morning work |
| Audit log | None | None | None | None | Read |

## Rules

- Visitors may use the one-click demo logins, or make an account of their own. Whoever signs up is a patient. No request
  can ask for another role, and a role written inside such a login is ignored.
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
- Phone numbers, emails and dates of birth are never sent to the AI.
- Public demo logins see fictional data only, cannot manage users, and are reset nightly.
- The real Admin account requires MFA and is separate from the demo Admin.
- Because anyone can open the demo Admin, a job applicant's email and phone are masked before saving, and
  no API returns contact-form messages. They are deleted at the nightly reset.
- One visitor can make 300 changes, ask for 5 emailed codes, send 40 assistant messages and start 6 calls a day. The visitor is counted by a
  code that changes daily; the address itself is never stored.
- The browser gets Cognito's ID token only. It cannot change the shared demo account's password.
- Nobody can open a file that a visitor uploaded. The API checks its first bytes, never stores its name,
  accepts at most 60 files a day of up to 4 MB, and storage deletes it within two days.
