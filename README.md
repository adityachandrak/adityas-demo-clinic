# Aditya's Demo Clinic

A full dental clinic platform: public website, patient, staff and doctor dashboards,
AI assistants, and automation, running serverless on AWS.

> Portfolio demo by Aditya Kumar. Not a real clinic. All people, prices and records are fictional.

## Status

Phase 7 of 10: the website books real slots, five demo logins open full dashboards, an AI assistant chats and
answers voice calls, and automation sends messages, drafts bills and orders, and works every morning by itself.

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
| CI/CD | GitHub Actions with OIDC, no stored AWS keys |
| AI | Gemini, Gemini Live, LangGraph, tool calling with human confirmation |

## Layout

```
frontend/          React website and demo logins
backend/           FastAPI app, demo data and tests
scripts/           Live checks, Gemini key setup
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
6. [docs/PHASE-6.md](docs/PHASE-6.md): AI assistants and voice calls.
7. [docs/PHASE-7.md](docs/PHASE-7.md): automation.

## Design documents

- [API contract](docs/openapi.yaml)
- [Data model](docs/data-model.md)
- [Permissions](docs/permissions.md)

The assistant's region check uses [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0).
