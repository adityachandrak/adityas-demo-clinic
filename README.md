# Aditya's Demo Clinic

A full dental clinic platform: public website, patient, staff and doctor dashboards,
AI assistants, and automation, running serverless on AWS.

> Portfolio demo by Aditya Kumar. Not a real clinic. All people, prices and records are fictional.

## Status

Phase 9 of 10: the website books real slots, five demo logins open full dashboards, an AI assistant chats and
answers voice calls, automation does the routine work, every merge is tested, approved and
released by GitHub, and attacks on the live site are part of the tests.

## Stack

| Area | Choice |
| --- | --- |
| Frontend | React, TypeScript, Vite, Three.js, hand-written CSS |
| Backend | Python, FastAPI on AWS Lambda |
| Data | DynamoDB (single table), S3 |
| Auth | Amazon Cognito |
| Automation | EventBridge events and schedule, AWS Lambda worker, SQS for failures |
| Edge | CloudFront with AWS WAF |
| Infrastructure | Terraform |
| CI/CD | GitHub Actions with OIDC (no stored AWS keys), approval gate, plan guard, daily drift check |
| Containers | Docker, Kubernetes (kind) tested on every pull request |
| Monitoring | CloudWatch dashboard and alarms, cost breaker |
| Testing | unittest, Playwright, axe, Schemathesis fuzzing, CodeQL, zizmor, pip-audit, gitleaks |
| AI | Gemini, Gemini Live, LangGraph, tool calling with human confirmation |

## Layout

```
frontend/          React website and demo logins
backend/           FastAPI app, demo data and tests
e2e/               Browser and accessibility tests
scripts/           Live checks, live attacks, cost breaker, Gemini key setup
infra/bootstrap/   Run once by hand: state bucket, GitHub OIDC role, budget alert
infra/app/         Website, API, database, sign-in, queues, alarms
docs/              API contract, data model, permissions, setup
k8s/               The API on Kubernetes, tested in CI
.github/workflows/ Checks, releases and the daily drift check
```

## Start here

1. [docs/SETUP.md](docs/SETUP.md): connect GitHub and AWS.
2. [docs/PHASE-2.md](docs/PHASE-2.md): put the site and API online.
3. [docs/PHASE-3.md](docs/PHASE-3.md): the clinic backend and demo data.
4. [docs/PHASE-4.md](docs/PHASE-4.md): the website with booking and demo logins.
5. [docs/PHASE-5.md](docs/PHASE-5.md): dashboards and report files.
6. [docs/PHASE-6.md](docs/PHASE-6.md): AI assistants and voice calls.
7. [docs/PHASE-7.md](docs/PHASE-7.md): automation.
8. [docs/PHASE-8.md](docs/PHASE-8.md): releases, Kubernetes test and monitoring.
9. [docs/PHASE-9.md](docs/PHASE-9.md): testing and security.

## Design documents

- [API contract](docs/openapi.yaml)
- [Data model](docs/data-model.md)
- [Permissions](docs/permissions.md)
- [Security: threats, controls and how to report a problem](SECURITY.md)

The assistant's region check uses [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0).
