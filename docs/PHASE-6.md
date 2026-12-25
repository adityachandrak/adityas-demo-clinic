# Phase 6: AI assistants and voice calls

Needs a Gemini API key from [Google AI Studio](https://aistudio.google.com/api-keys), in a project **without billing**.
From the project folder, signed in as an admin user:

```bash
scripts/set-gemini-key.sh           # checks the key, stores it encrypted in AWS; never in this repository
npm --prefix frontend ci
npm --prefix frontend run build
backend/build.sh
cd infra/app
terraform plan -out=phase6.tfplan   # 7 to add, 6 to change, 6 to destroy (old site files only)
terraform apply phase6.tfplan
cd ../..
scripts/check-site.sh "$(terraform -chdir=infra/app output -raw site_url)"
scripts/check-api.sh "$(terraform -chdir=infra/app output -raw site_url)"     # 41 live checks
```

Switch the assistant off at once (works within five minutes, without a deployment):

```bash
aws ssm delete-parameter --name /adityas-demo-clinic/gemini-api-key --region ap-south-1
```

## How it works

```
Chat:  browser -> CloudFront -> Lambda (LangGraph: think -> tools -> think ...) -> Gemini
Call:  browser <-> Gemini Live, with a one-time pass from Lambda; tool requests go browser -> Lambda
```

- `tools.py` holds the tools. Each one runs an ordinary API function as the signed-in user.
- `assistant.py` holds the agent loop, the limits and the endpoints. `gemini.py` is the only file that talks to Google.

## Design notes

- **The model proposes, a person decides.** A `propose_` tool stores the change for ten minutes. Only the Confirm
  button runs it, once. The wording on the card comes from our code, so the model cannot describe it falsely.
- **Prompt injection has little to gain.** Text in records may try to instruct the model, but the tools stay
  inside the user's role and nothing changes without Confirm.
- **The key never reaches the browser.** A voice call gets a pass that works once, for under five minutes, with
  the model, instructions and tools fixed inside it.
- **Little is sent to Google.** Phone numbers, emails and dates of birth are left out. The notice asks visitors to share
  nothing personal, because Google may read and reuse what its free service receives.
- **Region.** Google's terms allow only the paid service for users in the EEA, the UK and Switzerland, so
  the assistant refuses there. A CloudFront function passes on the address CloudFront saw, because a visitor can forge
  `X-Forwarded-For`. `regions.bin` holds the address ranges; `scripts/build-region-table.py` rebuilds it.
- **Limits.** 150 messages and 20 calls a day for the whole demo, 30 messages a conversation, four minutes a call. When
  Google's own free limit is reached first, a second model is tried, then a polite message appears.
- The assistant gives no diagnosis and no medicine advice.
