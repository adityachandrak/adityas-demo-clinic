# Aditya's Demo Clinic

A full dental clinic platform: public website, patient, staff and doctor dashboards,
AI assistants, and automation, running serverless on AWS.

> Portfolio demo by Aditya Kumar. Not a real clinic. All people, prices and records are fictional.

## Status

Phase 5 of 10: the website books real slots, and five demo logins open full dashboards for the patient,
front desk, doctor, accountant and admin. AI assistants follow in phase 6.

## Stack

| Area | Choice |
| --- | --- |
| Frontend | React, TypeScript, Vite, Three.js, hand-written CSS |
| Backend | Python, FastAPI on AWS Lambda |
| Data | DynamoDB (single table), S3 |
| Auth | Amazon Cognito |
| Edge | CloudFront with AWS WAF |
| Infrastructure | Terraform |
| CI/CD | GitHub Actions with OIDC, no stored AWS keys |
| AI | Gemini, LangGraph, tool calling |

## Layout

```
frontend/          React website and demo logins
backend/           FastAPI app, demo data and tests
scripts/           Live API check
infra/bootstrap/   Run once by hand: state bucket, GitHub OIDC role, budget alert
infra/app/         Website, API, database, sign-in, queues, alarms
docs/              API contract, data model, permissions, setup
.github/workflows/ CI and the AWS connection check
```

## Start here

1. [docs/SETUP.md](docs/SETUP.md): connect GitHub and AWS.
2. [docs/PHASE-2.md](docs/PHASE-2.md): put the site and API online.
3. [docs/PHASE-3.md](docs/PHASE-3.md): the clinic backend and demo data.
4. [docs/PHASE-4.md](docs/PHASE-4.md): the website with booking and demo logins.
5. [docs/PHASE-5.md](docs/PHASE-5.md): dashboards and report files.

## Design documents

- [API contract](docs/openapi.yaml)
- [Data model](docs/data-model.md)
- [Permissions](docs/permissions.md)
