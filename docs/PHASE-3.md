# Phase 3: clinic backend

Signed in as an admin user (`export AWS_PROFILE=clinic`), from the project folder:

```bash
backend/build.sh                                  # collects the API and its libraries
cd infra/app
terraform plan -out=phase3.tfplan                 # 10 to add, 3 to change, 0 to destroy
terraform apply phase3.tfplan
aws lambda invoke --function-name "$(terraform output -raw reset_function)" \
  --region ap-south-1 --cli-read-timeout 900 /dev/stdout                      # fills the demo data
cd ../..
scripts/check-api.sh "$(terraform -chdir=infra/app output -raw site_url)"     # 25 live checks
```

Run `backend/build.sh` before every later `terraform plan` too, or the plan cannot find the package.

Tests on your own computer (Python 3.13):

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt
.venv/bin/python -m unittest discover -s backend/tests
```

## Design notes

- `docs/openapi.yaml` is the contract. Tests compare paths, roles and fields with the running code.
- Booking puts one lock per 30 minutes and the appointment in one transaction, so a slot is never sold twice.
- Stock is used earliest expiry first. A version number stops two people overwriting each other.
- Money is added up on the server. A total sent by the browser is refused.
- Every write also stores an audit entry in the same transaction. Opening a clinical record is audited as well.
- A separate function with its own role refills the demo data every night at 03:30 India time.
- Uploads arrive in phase 5 and the assistant in phase 6.
