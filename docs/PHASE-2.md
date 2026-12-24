# Phase 2: website and API on AWS

Run from `infra/app`, signed in as an admin user (`export AWS_PROFILE=clinic`).

```bash
cp terraform.tfvars.example terraform.tfvars   # fill in your email
terraform init -backend-config="bucket=$(terraform -chdir=../bootstrap output -raw state_bucket)"
terraform plan -out=phase2.tfplan
terraform apply phase2.tfplan
```

Then, in the CloudFront console, move the distribution to the **Free** flat-rate plan. It attaches
AWS WAF at no charge. Terraform ignores that attachment on purpose.

Check:

```bash
curl -s "$(terraform output -raw site_url)/api/health"                      # {"status": "healthy", ...}
curl -s -o /dev/null -w '%{http_code}\n' "$(terraform output -raw api_direct_url)"   # 403
```

## Design notes

- The bucket is private and the Lambda URL needs a signed request, so CloudFront is the only way in.
- CloudFront signs API requests in the `Authorization` header. The browser therefore sends its own
  sign-in token in `x-clinic-token`, and a SHA-256 of the body in `x-amz-content-sha256` on writes.
- No custom cache or header policies: the Free plan accepts AWS-managed ones only. The content
  security policy lives in `index.html`.
- DynamoDB uses provisioned capacity inside the always-free allowance, which is also a cost ceiling.
- The distribution cannot be deleted while it is on a plan. Cancel the plan first.
