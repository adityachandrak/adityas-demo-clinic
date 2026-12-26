import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { mount } from "./layout";

const REPO = "https://github.com/adityachandrak/adityas-demo-clinic";

/** Asks the live API three times and shows the middle answer time. */
function Live() {
  const [state, setState] = useState<{ ok: boolean; milliseconds: number } | null>(null);
  const measure = useCallback(async () => {
    setState(null);
    const times: number[] = [];
    try {
      for (let i = 0; i < 3; i++) {
        const start = performance.now();
        await api("GET", "/health");
        times.push(performance.now() - start);
      }
      setState({ ok: true, milliseconds: Math.round(times.sort((a, b) => a - b)[1]!) });
    } catch {
      setState({ ok: false, milliseconds: 0 });
    }
  }, []);
  useEffect(() => void measure(), [measure]);
  return (
    <div className="panel glass solid">
      <h2>Live right now</h2>
      <p role="status">
        {!state && "Asking the API and its database…"}
        {state?.ok &&
          `The API and its database answered in ${state.milliseconds} ms, measured from your browser.`}
        {state && !state.ok && "The API did not answer just now. The pages still work without it."}
      </p>
      <div className="row">
        <button className="btn glass small" onClick={measure} disabled={!state}>
          Measure again
        </button>
      </div>
    </div>
  );
}

const LAYERS: [string, [string, string][]][] = [
  ["Visitor", [["Browser", "React, TypeScript and a Three.js room"]]],
  ["Edge", [["CloudFront and WAF", "The only public door"]]],
  [
    "Application",
    [
      ["S3", "Website files, private"],
      ["Lambda API", "Python and FastAPI"],
      ["Cognito", "Sign-in and roles"],
    ],
  ],
  [
    "Data and work",
    [
      ["DynamoDB", "One table, no double booking"],
      ["EventBridge", "Events and a morning clock"],
      ["Lambda worker", "Messages, draft bills, orders"],
      ["Gemini", "Chat and voice, through tools"],
    ],
  ],
];

const DECISIONS: [string, string][] = [
  [
    "Serverless instead of servers",
    "A demo is idle most of the day. Lambda bills only while it works, and a small database stays inside AWS's free allowance. The price is a slower first request.",
  ],
  [
    "Kubernetes only in the tests",
    "A cluster on AWS bills by the hour. The same API runs in a real cluster on every pull request, so it stays portable without that bill.",
  ],
  [
    "The AI proposes, a person confirms",
    "The model can read and prepare. Only a button press changes a visit, and the API checks the person's role again.",
  ],
  [
    "One database transaction per booking",
    "The visit and its time slots are saved together or not at all. Two people can never get the same slot.",
  ],
  [
    "No cloud key in GitHub",
    "GitHub proves who it is and gets access for an hour at most. A release may replace code, nothing else, and waits for approval.",
  ],
  [
    "A breaker for the bill",
    "If someone floods the API, it switches itself off before the free allowance ends. The website stays up.",
  ],
];

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="panel glass solid">
      <h2>{title}</h2>
      {children}
    </div>
  );
}

function About() {
  return (
    <section className="band page">
      <div className="in">
        <div className="head glass">
          <h1>How this demo works</h1>
          <p>
            One person's portfolio project: a clinic website, five dashboards, an AI that chats and answers
            calls, and the cloud platform under them. Aditya Kumar designed and runs it, with AI coding tools
            as help.
          </p>
          <div className="row">
            <a className="btn main" href={REPO}>
              Read the code
            </a>
            <a className="btn glass" href="mailto:adityachandrakar268@gmail.com">
              Email Aditya
            </a>
          </div>
        </div>
        <Section title="Try it in two minutes">
          <ol className="steps">
            <li>
              <a href="/#book">Book a visit</a>. The slot is really reserved, and nobody else can take it.
            </li>
            <li>
              <a href="/app.html">Open the patient demo</a> and look at Messages. The confirmation arrived by
              itself.
            </li>
            <li>In AI assistant, ask for another time, or start a call. Hindi and English both work.</li>
            <li>Switch to the front desk, pick that day, and find the same visit there.</li>
          </ol>
        </Section>
        <Live />
        <Section title="Architecture">
          <ol className="layers">
            {LAYERS.map(([name, parts]) => (
              <li key={name}>
                <h3>{name}</h3>
                <ul>
                  {parts.map(([part, about]) => (
                    <li key={part}>
                      <b>{part}</b>
                      <span>{about}</span>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
          <p className="gap">
            Terraform describes all of it. GitHub Actions tests every change, compares it with AWS and
            releases it after approval.
          </p>
        </Section>
        <Section title="Decisions, and what they cost">
          <dl className="decisions">
            {DECISIONS.map(([title, why]) => (
              <div key={title}>
                <dt>{title}</dt>
                <dd>{why}</dd>
              </div>
            ))}
          </dl>
        </Section>
        <Section title="What it is not">
          <p>
            It is not ready for real patients. That would need personal logins with a second factor, backups,
            a paid AI plan, legal advice and an independent security audit. The{" "}
            <a href={`${REPO}/blob/main/SECURITY.md`}>security page</a> lists threats, controls and known
            limits.
          </p>
        </Section>
      </div>
    </section>
  );
}

mount(<About />, 0.75);
