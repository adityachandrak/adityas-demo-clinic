# Aditya's Demo Clinic

A dental clinic platform on AWS: a public website with real booking, five role dashboards, an AI that chats and
answers voice calls, visitors' own accounts, simulated payments, stock that follows by itself, and releases that are tested
and attacked.

**[Open the live demo](https://d1p1k1aaguoxki.cloudfront.net)** · [How it works](https://d1p1k1aaguoxki.cloudfront.net/about.html) · [Security](SECURITY.md)

[![The website: a 3D clinic behind glass cards](docs/images/home.jpg)](https://d1p1k1aaguoxki.cloudfront.net)

**[Watch one visit go through the whole clinic](https://d1p1k1aaguoxki.cloudfront.net/about.html)**, in under two minutes: sign-up, booking, bill,
supplies, medicine, payment.

> Portfolio project by Aditya Kumar. Not a real clinic. All people, prices and records are fictional.

## Try it in two minutes

1. [Book a visit](https://d1p1k1aaguoxki.cloudfront.net/#book). The slot is really reserved in the database.
2. [Open the patient demo](https://d1p1k1aaguoxki.cloudfront.net/app.html), one click and no password. The confirmation is under Messages.
3. In AI assistant, chat or start a call, in Hindi or English. It books only after you press Confirm.
4. Under Bills, press Pay now. It is a simulation: no money moves, and it never asks for a real card.
5. As front desk, press Complete on Priya Sharma's root canal. The bill, the supplies and a new order follow by themselves.
6. Switch to doctor, accountant or admin and see the same clinic from their side.
7. Or press Create account and make your own, with a code by email and an authenticator app.

| Admin | One completed visit |
| --- | --- |
| ![Income, expenses and top treatments](docs/images/admin.jpg) | ![The supplies, the bill and the order that followed by themselves](docs/images/automation.jpg) |

| Simulated payment | Dentist |
| --- | --- |
| ![Approving a payment with a demo code](docs/images/pay.jpg) | ![Dental chart and notes](docs/images/record.jpg) |

## Architecture

```mermaid
flowchart LR
  visitor([Browser]) --> edge[CloudFront and WAF]
  edge --> site[(S3 website)]
  edge --> api[Lambda API, FastAPI]
  api --> auth[Cognito]
  api --> data[(DynamoDB)]
  api --> files[(S3 reports)]
  api <--> ai[Gemini chat]
  visitor <-. voice, with a one-time pass .-> live[Gemini Live]
  api -- events --> bus[EventBridge]
  bus --> worker[Lambda worker]
  worker --> data
  worker --> mail[SNS email to the owner]
  github[GitHub Actions] -. tested, approved release .-> edge
```

## Decisions, and what they cost

| Decision | Why | The price |
| --- | --- | --- |
| Serverless | A demo is idle most of the day; Lambda bills only while it works | A slower first request |
| One DynamoDB table | Each screen is one or two reads, and a booking is one transaction | New kinds of questions need a new index |
| Kubernetes only in CI | A cluster on AWS bills by the hour; the API still runs in a real one on every pull request | It shows the skill, not production traffic |
| Payments are simulated | A real payment company needs a registered business. The server still sets the amount and checks a code | It proves the flow, not a bank connection |
| A role needs the owner's yes | People who may choose their own role would choose admin | The owner has to answer requests |
| The AI only proposes | A language model can be talked into things, so a person confirms every change | One more click |
| Two GitHub roles, no stored key | The release role can replace code and nothing else, after approval | Infrastructure changes are applied by hand |
| Cost breaker | A flood of requests would otherwise be paid by one person | The API can go dark for a day |

## Stack

| Area | Choice |
| --- | --- |
| Frontend | React, TypeScript, Vite, Three.js, hand-written CSS |
| Backend | Python, FastAPI on AWS Lambda |
| Data | DynamoDB (single table), S3 |
| Auth | Amazon Cognito: codes by email, authenticator app, roles that only the owner gives |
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
frontend/          React website, demo logins and sign-up
backend/           FastAPI app, demo data and tests
e2e/               Browser and accessibility tests
scripts/           Live checks, live attacks, cost breaker, Gemini key setup
infra/bootstrap/   Run once by hand: state bucket, GitHub OIDC role, budget alert
infra/app/         Website, API, database, sign-in, queues, alarms
docs/              API contract, data model, permissions, phase notes
k8s/               The API on Kubernetes, tested in CI
.github/workflows/ Checks, releases and the daily drift check
```

## Build it yourself

1. [docs/SETUP.md](docs/SETUP.md): connect GitHub and AWS.
2. [docs/PHASE-2.md](docs/PHASE-2.md): put the site and API online.
3. [docs/PHASE-3.md](docs/PHASE-3.md): the clinic backend and demo data.
4. [docs/PHASE-4.md](docs/PHASE-4.md): the website with booking and demo logins.
5. [docs/PHASE-5.md](docs/PHASE-5.md): dashboards and report files.
6. [docs/PHASE-6.md](docs/PHASE-6.md): AI assistants and voice calls.
7. [docs/PHASE-7.md](docs/PHASE-7.md): automation.
8. [docs/PHASE-8.md](docs/PHASE-8.md): releases, Kubernetes test and monitoring.
9. [docs/PHASE-9.md](docs/PHASE-9.md): testing and security.
10. [docs/PHASE-10.md](docs/PHASE-10.md): presenting it.
11. [docs/PHASE-11.md](docs/PHASE-11.md): visitors' own accounts, with a code by email.
12. [docs/PHASE-12.md](docs/PHASE-12.md): forgot password, authenticator app and delete my account.
13. [docs/PHASE-13.md](docs/PHASE-13.md): asking to work at the clinic, and the owner's yes.
14. [docs/PHASE-14.md](docs/PHASE-14.md): Pay now, simulated.
15. [docs/PHASE-15.md](docs/PHASE-15.md): stock that follows visits, payments and deliveries.
16. [docs/PHASE-16.md](docs/PHASE-16.md): the last tests, and how to show the demo.

## Design documents

- [API contract](docs/openapi.yaml)
- [Data model](docs/data-model.md)
- [Permissions](docs/permissions.md)
- [Security: threats, controls and how to report a problem](SECURITY.md)

The assistant's region check uses [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0).

## How it was built

Designed, deployed and operated by Aditya Kumar, with AI coding tools as help. It is a demo: before real patients it
would need closed logins instead of open demo roles, a licensed payment company, backups, a paid AI plan, legal advice and an independent audit.
