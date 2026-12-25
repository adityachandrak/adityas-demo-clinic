# Phase 5: dashboards and report files

From the project folder, signed in as an admin user:

```bash
npm --prefix frontend ci
npm --prefix frontend run build
backend/build.sh
cd infra/app
terraform plan -out=phase5.tfplan   # 13 to add, 6 to change, 7 to destroy (old site files only)
terraform apply phase5.tfplan
aws lambda invoke --function-name "$(terraform output -raw reset_function)" \
  --region ap-south-1 --cli-read-timeout 900 /dev/stdout     # adds the sample reports
cd ../..
scripts/check-site.sh "$(terraform -chdir=infra/app output -raw site_url)"
scripts/check-api.sh "$(terraform -chdir=infra/app output -raw site_url)"     # 32 live checks
```

Report uploads work on the live site only: storage refuses pages from any other address, localhost included.

## Design notes

- Each role sees its own tabs, but the API checks every request again. Hiding a tab is not the control.
- A report goes from the browser straight to a private bucket, with a form that fixes its type, size and name
  for five minutes. The API then checks the first bytes before listing it.
- Because the demo logins are open to everyone, nobody can open a visitor's file. Only our own samples can be
  downloaded, through links that last one minute.
- Charts are plain SVG with every value written out, so colour is never the only clue.
- The 3D background is as tall as the largest phone viewport, so a hiding address bar leaves no gap.
