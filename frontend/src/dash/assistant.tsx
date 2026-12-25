import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  api,
  type AssistantReply,
  type AssistantStatus,
  type Call,
  type ProposedAction,
  type Role,
} from "../api";
import { type CallState, type LiveCall, startCall } from "../call";
import { Loading, Panel, Problem, useAction, useClinic, useData } from "./ui";

type Line = { who: "me" | "ai" | "done"; text: string };
type Talk = { id?: string; lines: Line[]; proposal?: ProposedAction | null };

const IDEAS: Record<Role, string[]> = {
  patient: ["When is my next visit?", "Book a cleaning for tomorrow evening", "रूट कैनाल का कितना लगेगा?"],
  staff: ["How does today look?", "Which stock is running low?", "Which bills are unpaid this month?"],
  doctor: ["Who are my patients today?", "Summarise Priya Sharma's record", "What expires soon?"],
  admin: ["How is this month going?", "Which bills are unpaid?", "What should we order?"],
  accountant: [],
};
const GREETING: Record<Role, string> = {
  patient: "Hello! I can answer questions about the clinic, and book, move or cancel your visits.",
  staff: "Hello! Ask me about today's visits, patients, unpaid bills or stock.",
  doctor: "Hello! I can list your visits and sum up what a patient's record says.",
  admin: "Hello! Ask me about visits, bills, stock or this month's numbers.",
  accountant: "",
};

// Kept while the page is open, so looking at another tab does not lose the conversation.
const talks = new Map<string, Talk>();
const AGREED = "clinic-ai-agreed";
let agreedHere = false;

function useAgreed() {
  const [agreed, setAgreed] = useState(() => {
    try {
      return agreedHere || sessionStorage.getItem(AGREED) === "yes";
    } catch {
      return agreedHere;
    }
  });
  function agree() {
    agreedHere = true;
    try {
      sessionStorage.setItem(AGREED, "yes");
    } catch {
      // Private windows may refuse storage; the answer still counts until the page closes.
    }
    setAgreed(true);
  }
  return [agreed, agree] as const;
}

/** The change the assistant prepared. Only this button makes it happen. */
function Proposal({
  proposal,
  onDone,
  onDrop,
}: {
  proposal: ProposedAction;
  onDone: (summary: string) => void;
  onDrop: () => void;
}) {
  const { busy, problem, run } = useAction();
  return (
    <div className="proposal" role="group" aria-label="Waiting for your confirmation">
      <p>
        <b>{proposal.summary}</b>
      </p>
      <div className="row">
        <button
          className="btn main small"
          disabled={busy}
          onClick={() =>
            run(async (token) => {
              const path = `/assistant/actions/${proposal.id}/confirmation`;
              onDone((await api<{ summary: string }>("POST", path, { token })).summary);
            })
          }
        >
          {busy ? "Saving…" : "Confirm"}
        </button>
        <button className="btn glass small" disabled={busy} onClick={onDrop}>
          Not now
        </button>
      </div>
      <Problem text={problem} />
    </div>
  );
}

function Lines({ lines, wait }: { lines: Line[]; wait?: boolean }) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [lines, wait]);
  return (
    <ol className="talk" ref={list} aria-live="polite" tabIndex={0} aria-label="Conversation">
      {lines.map((line, index) => (
        <li key={index} className={line.who}>
          <span className="off-screen">{{ me: "You: ", ai: "Assistant: ", done: "Done: " }[line.who]}</span>
          {line.text}
        </li>
      ))}
      {wait && <li className="ai wait">Thinking…</li>}
    </ol>
  );
}

function Chat() {
  const { token, role } = useClinic();
  const [talk, setTalk] = useState<Talk>(
    () => talks.get(token) ?? { lines: [{ who: "ai", text: GREETING[role] }] },
  );
  const [text, setText] = useState("");
  const { busy, problem, run } = useAction();
  useEffect(() => void talks.set(token, talk), [token, talk]);
  const add = (line: Line, rest: Partial<Talk> = {}) =>
    setTalk((old) => ({ ...old, ...rest, lines: [...old.lines, line] }));

  async function ask(question: string) {
    if (!question.trim() || busy) return;
    const before = talk;
    add({ who: "me", text: question.trim() }, { proposal: null });
    setText("");
    const answered = await run(async (token) => {
      const body = { text: question.trim(), conversationId: talk.id };
      const reply = await api<AssistantReply>("POST", "/assistant/messages", { token, body, seconds: 29 });
      add({ who: "ai", text: reply.text }, { id: reply.conversationId, proposal: reply.proposedAction });
    });
    if (!answered) {
      setTalk(before);
      setText(question);
    }
  }

  return (
    <Panel title="Chat">
      <Lines lines={talk.lines} wait={busy} />
      {talk.proposal && (
        <Proposal
          key={talk.proposal.id}
          proposal={talk.proposal}
          onDone={(summary) => add({ who: "done", text: summary }, { proposal: null })}
          onDrop={() => setTalk((old) => ({ ...old, proposal: null }))}
        />
      )}
      {talk.lines.length === 1 && (
        <div className="chips gap">
          {IDEAS[role].map((idea) => (
            <button className="btn glass small" key={idea} disabled={busy} onClick={() => ask(idea)}>
              {idea}
            </button>
          ))}
        </div>
      )}
      <form
        className="say"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void ask(text);
        }}
      >
        <label>
          Your message
          <input
            value={text}
            maxLength={1000}
            autoComplete="off"
            enterKeyHint="send"
            onChange={(event) => setText(event.target.value)}
          />
        </label>
        <button className="btn main" disabled={busy || !text.trim()}>
          Send
        </button>
      </form>
      <Problem text={problem} />
      {talk.lines.length > 1 && (
        <div className="row">
          <button
            className="btn glass small"
            disabled={busy}
            onClick={() => setTalk({ lines: [{ who: "ai", text: GREETING[role] }] })}
          >
            Start again
          </button>
        </div>
      )}
    </Panel>
  );
}

const STATES: Record<CallState, string> = {
  connecting: "Connecting…",
  listening: "Listening. Speak in Hindi or English.",
  speaking: "The assistant is speaking. You can interrupt.",
};

function VoiceCall() {
  const { token } = useClinic();
  const [state, setState] = useState<CallState | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [proposal, setProposal] = useState<ProposedAction | null>(null);
  const [note, setNote] = useState("");
  const live = useRef<LiveCall | null>(null);
  const shown = useRef(true);
  useEffect(() => {
    shown.current = true;
    return () => {
      shown.current = false;
      live.current?.end();
    };
  }, []);

  async function start() {
    setNote("");
    setLines([]);
    setProposal(null);
    let id = "";
    const call = await startCall(
      async () => {
        const pass = await api<Call>("POST", "/assistant/calls", { token });
        id = pass.id;
        return pass;
      },
      {
        onState: setState,
        onWords: (who, text, fresh) =>
          setLines((old) => {
            const last = old.at(-1);
            return fresh || !last || last.who !== who
              ? [...old, { who, text: text.trimStart() }]
              : [...old.slice(0, -1), { who, text: last.text + text }];
          }),
        onTool: async (name, args) => {
          const answer = await api<{ result: unknown; proposedAction?: ProposedAction }>(
            "POST",
            `/assistant/calls/${id}/tools`,
            { token, body: { name, arguments: args } },
          );
          if (answer.proposedAction) setProposal(answer.proposedAction);
          return answer.result;
        },
        onEnd: (problem) => {
          setState(null);
          setNote(problem);
          live.current = null;
        },
      },
    );
    live.current = call;
    if (!shown.current) call.end();
  }

  return (
    <Panel
      title="Call the clinic"
      hint="Talk to the AI receptionist through this page. No phone number, up to four minutes."
    >
      <div className="row">
        {state ? (
          <button className="btn main" onClick={() => live.current?.end()} disabled={state === "connecting"}>
            Hang up
          </button>
        ) : (
          <button className="btn main" onClick={() => void start()}>
            Start a call
          </button>
        )}
      </div>
      <p className="calling" role="status">
        {state && <i className={state} aria-hidden="true" />}
        {state ? STATES[state] : note}
      </p>
      {lines.length > 0 && <Lines lines={lines} />}
      {proposal && (
        <Proposal
          key={proposal.id}
          proposal={proposal}
          onDone={(summary) => {
            setProposal(null);
            setLines((old) => [...old, { who: "done", text: summary }]);
            live.current?.tell(`(The person pressed Confirm. Result: ${summary})`);
          }}
          onDrop={() => {
            setProposal(null);
            live.current?.tell("(The person pressed Not now. Nothing changed.)");
          }}
        />
      )}
    </Panel>
  );
}

export function Assistant() {
  const { role } = useClinic();
  const { data, problem, load } = useData<AssistantStatus>("/assistant");
  const [agreed, agree] = useAgreed();
  if (!data) return <Loading problem={problem} retry={load} />;
  if (!data.available) {
    return (
      <Panel title="Assistant">
        <p>{data.message}</p>
      </Panel>
    );
  }
  if (!agreed) {
    return (
      <Panel title="Before you start">
        <ul className="points">
          <li>You will talk to an AI, not a person. It can be wrong.</li>
          <li>
            It runs on Google's free Gemini service. What you type or say goes to Google, which may let people
            read it and use it to improve its products.
          </li>
          <li>Please share nothing personal, and nothing about your own health. This is a public demo.</li>
          <li>It gives no medical advice. For a real problem, see a real dentist.</li>
          <li>You must be 18 or older.</li>
        </ul>
        <div className="row">
          <button className="btn main" onClick={agree}>
            I am 18 or older, continue
          </button>
        </div>
        <p className="hint gap">
          Google does not offer this free service in the EEA, the UK and Switzerland, so we check your region
          first. <a href="https://db-ip.com">IP Geolocation by DB-IP</a>
        </p>
      </Panel>
    );
  }
  return (
    <>
      {role === "patient" && <VoiceCall />}
      <Chat />
    </>
  );
}
