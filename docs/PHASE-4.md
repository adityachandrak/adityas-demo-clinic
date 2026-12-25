# Phase 4: website with real booking

Needs Node 22.12 or newer. From the project folder, signed in as an admin user:

```bash
npm --prefix frontend ci
npm --prefix frontend run build     # writes frontend/dist
npm --prefix frontend run preview   # optional: look at it on http://localhost:4173
backend/build.sh                    # Terraform reads this package too
cd infra/app
terraform plan -out=phase4.tfplan   # only site files change
terraform apply phase4.tfplan
```

## Design notes

- Booking signs the visitor in as the fictional demo patient. No name, phone or email is asked for.
- If two people pick the same slot, the second gets a clear message and fresh times.
- The sign-in token lasts 30 minutes and lives in one browser tab (`sessionStorage`).
- The content security policy allows our own files only: no third-party scripts, fonts or trackers.
- Files in `assets/` have a fingerprint in their name and are cached for a year; pages are always rechecked.
- There is no public sign-up, so the demo never holds real people's accounts.
