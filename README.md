# Aditya's Demo Clinic

A full dental clinic platform: public website, patient, staff and doctor dashboards,
AI assistants, and automation, running serverless on AWS.

> Portfolio demo by Aditya Kumar. Not a real clinic. All people, prices and records are fictional.

## Status

Phase 1 of 10: foundations. Nothing here deploys the application yet.

## Stack

| Area | Choice |
| --- | --- |
| Frontend | React, TypeScript, Vite, Tailwind |
| Backend | Python, FastAPI on AWS Lambda |
| Data | DynamoDB (single table), S3 |
| Auth | Amazon Cognito |
| Edge | CloudFront with AWS WAF |
| Infrastructure | Terraform |
| CI/CD | GitHub Actions with OIDC, no stored AWS keys |
| AI | Gemini, LangGraph, tool calling |

## Layout

```
frontend/          React app (phase 4 and 5)
backend/           FastAPI app (phase 3)
infra/bootstrap/   Run once by hand: state bucket, GitHub OIDC role, budget alert
docs/              API contract, data model, permissions, setup
.github/workflows/ CI and the AWS connection check
```

## Start here

Follow [docs/SETUP.md](docs/SETUP.md).

## Design documents

- [API contract](docs/openapi.yaml)
- [Data model](docs/data-model.md)
- [Permissions](docs/permissions.md)
