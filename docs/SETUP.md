# Phase 1 setup

Goal: GitHub Actions signs in to AWS and shows its role, with no access key stored anywhere.

You need Git, the [GitHub CLI](https://cli.github.com), the AWS CLI and Terraform 1.10 or newer
on your computer. Never paste a password, access key or API key into a chat or a commit.

## 1. Secure the AWS account

1. Sign in as root, turn on MFA, and confirm root has no access keys.
2. Open Billing and confirm this month's charges are zero.
3. For daily work use an IAM Identity Center or IAM admin user with MFA, not root.
4. Sign in from the terminal and confirm the account:

```bash
aws sts get-caller-identity
```

## 2. Create the public repository

From the project folder:

```bash
gh auth login
git init -b main
git add .
git status   # check: no .tfvars, .tfstate or .env files listed
git commit -m "Phase 1: foundations"
gh repo create adityachandrak/adityas-demo-clinic --public --source=. --push
```

## 3. Read the GitHub IDs

```bash
gh api repos/adityachandrak/adityas-demo-clinic --jq '"github_owner_id = \"\(.owner.id)\"\ngithub_repo_id  = \"\(.id)\""'
```

GitHub puts these IDs in the sign-in token of every repository created after 15 July 2026.
Older tutorials leave them out, and AWS then refuses the token.

## 4. Check for an existing GitHub provider

An AWS account holds only one. An earlier project may have created it:

```bash
aws iam list-open-id-connect-providers
```

If `token.actions.githubusercontent.com` is listed, set `create_github_oidc_provider = false`
in the next step.

## 5. Create the foundations

```bash
cd infra/bootstrap
cp terraform.tfvars.example terraform.tfvars   # fill in the IDs and your email
terraform init
terraform plan
terraform apply
```

Read the plan before typing `yes`. It should only add resources, never change or destroy any.

Commit `.terraform.lock.hcl`. Keep `terraform.tfstate` on your computer with a backup; do not commit it.

## 6. Tell GitHub which role to use

These are identifiers, not secrets:

```bash
gh variable set AWS_DEPLOY_ROLE_ARN --body "$(terraform output -raw deploy_role_arn)"
gh variable set AWS_REGION --body "$(terraform output -raw aws_region)"
```

## 7. Gate check

```bash
gh workflow run aws-check.yml
gh run watch
```

Phase 1 passes when the log shows `assumed-role/adityas-demo-clinic-github-deploy`.

If it says `Not authorized to perform sts:AssumeRoleWithWebIdentity`, the two IDs are the first
thing to check: compare `terraform output expected_github_subject` with step 3.

## Cost

IAM roles and the budget alert are free. The state bucket holds a few kilobytes, which can cost
a fraction of a cent a month. The alert emails when actual spend passes $0.10 or the forecast
passes $1. It warns; it does not stop spending.
