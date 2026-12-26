# Phase 8: DevOps

One-time setup, signed in to AWS as an admin user and to GitHub as the repository's owner:

```bash
backend/build.sh && npm --prefix frontend ci && npm --prefix frontend run build
terraform -chdir=infra/app plan -out=phase8.tfplan        # 1 to add, up to 3 to change, 0 to destroy
terraform -chdir=infra/app apply phase8.tfplan
terraform -chdir=infra/bootstrap plan -out=phase8.tfplan  # 3 to add, 1 to change, 0 to destroy
terraform -chdir=infra/bootstrap apply phase8.tfplan
scripts/setup-github.sh
```

## From a change to the live site

```
pull request -> 6 checks, one of them a real Kubernetes cluster -> merge
merge        -> the checks again -> plan -> guard -> your approval -> release -> 37 live checks
every day    -> AWS is compared with main; a difference fails the run and GitHub emails the owner
```

- **Go back:** Actions, Deploy, Run workflow, and give an earlier commit of `main`. It passes the same guard and approval.
- **Infrastructure changes** (permissions, database, sign-in, settings) are refused by the guard. Apply them from your
  own computer before merging; the release then finds nothing left to do.

## Design notes

- **No AWS key is stored anywhere.** GitHub proves who it is for each job and gets access for an hour at most.
- **Two roles.** The one that plans can only look. The one that releases exists only behind the `production`
  environment, and can replace the website's files and the functions' code, nothing else.
- **The guard is code with tests** (`scripts/plan-guard.py`). It lists names only, because these logs are public.
- **Kubernetes without a bill.** The live site stays on Lambda, which costs nothing when idle. On every pull request the
  same API is built as a container and started on a cluster inside the GitHub runner: two copies, no root,
  read-only disk, and an update under traffic. Demo logins need Cognito, so the cluster serves the public API.
- **Actions are pinned by commit**, and Dependabot proposes updates once a month.
- **Dashboard:** CloudWatch, Dashboards, `adityas-demo-clinic`.
- GitHub pauses scheduled workflows after 60 days without activity in a public repository.
