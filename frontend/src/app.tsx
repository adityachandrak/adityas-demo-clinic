import { type ReactNode, useCallback, useEffect, useState } from "react";
import { Account, type Step } from "./account";
import { api, ApiError, type Me, type Role, session, type Session, signIn, signOut } from "./api";
import { Assistant } from "./dash/assistant";
import { Automation, Messages } from "./dash/automation";
import { Bills, Expenses, Overview } from "./dash/money";
import { MyAccount } from "./dash/my-account";
import { Patients } from "./dash/patients";
import { Pay } from "./dash/pay";
import { MyRecord } from "./dash/record";
import { Stock } from "./dash/stock";
import { Audit, Hiring, MyWork, Team } from "./dash/team";
import { ClinicContext, Loading } from "./dash/ui";
import { DayView, MyVisits } from "./dash/visits";
import { message } from "./format";
import { mount } from "./layout";

const ROLES: [Role, string, string][] = [
  ["patient", "Patient", "Visits, dental chart, reports, bills, and an AI you can chat with or call."],
  ["staff", "Front desk", "Check-in, patients, bills and medicine stock."],
  ["doctor", "Doctor", "Today's patients, records, notes and prescriptions."],
  ["accountant", "Accountant", "Income, expenses and unpaid bills."],
  ["admin", "Admin", "The whole clinic: money, team, hiring and audit log."],
];

type Tab = [id: string, name: string, view: () => ReactNode];

function tabs(role: Role, open: string, openPatient: (id: string) => void): Tab[] {
  const day: Tab = ["today", "Today", () => <DayView onOpen={role === "staff" ? undefined : openPatient} />];
  const patients: Tab = ["patients", "Patients", () => <Patients open={open} onOpen={openPatient} />];
  const bills: Tab = [
    "bills",
    "Bills",
    () => (role === "patient" && open ? <Pay key={open} id={open} /> : <Bills />),
  ];
  const stock: Tab = ["stock", "Stock", () => <Stock />];
  const work: Tab = ["work", "My shifts", () => <MyWork />];
  const overview: Tab = ["overview", "Overview", () => <Overview />];
  const expenses: Tab = ["expenses", "Expenses", () => <Expenses />];
  const automation: Tab = ["automation", "Automation", () => <Automation />];
  const assistant: Tab = ["assistant", "AI assistant", () => <Assistant />];
  switch (role) {
    case "patient":
      return [
        ["visits", "Visits", () => <MyVisits />],
        ["record", "My record", () => <MyRecord />],
        bills,
        ["messages", "Messages", () => <Messages />],
        assistant,
      ];
    case "staff":
      return [day, patients, bills, stock, work, automation, assistant];
    case "doctor":
      return [day, patients, stock, work, assistant];
    case "accountant":
      return [overview, bills, expenses, stock, work];
    case "admin":
      return [
        overview,
        day,
        patients,
        bills,
        expenses,
        stock,
        ["team", "Team", () => <Team />],
        ["hiring", "Hiring", () => <Hiring />],
        ["audit", "Audit log", () => <Audit />],
        automation,
        assistant,
      ];
  }
}

/** The part after # in the address, so the browser's back button moves between tabs. */
function useHash(): string {
  const [hash, setHash] = useState(location.hash.slice(1));
  useEffect(() => {
    const update = () => {
      setHash(location.hash.slice(1));
      scrollTo({ top: 0, behavior: "instant" });
    };
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return hash;
}

function SignedIn({ current, onLeave }: { current: Session; onLeave: (note?: string) => void }) {
  const { token, own } = current;
  const [me, setMe] = useState<Me | null>(null);
  // The role of an own account can change while the page is open. The server checks it again on every request.
  const role = (own && me?.roles[0]) || current.role;
  const [problem, setProblem] = useState("");
  const [tab, detail = ""] = useHash().split("/") as [string, string?];
  const expired = useCallback(
    () =>
      onLeave(
        own ? "Your session ended. Please sign in again." : "Your demo session ended. Choose a role again.",
      ),
    [onLeave, own],
  );
  const load = useCallback(() => {
    setProblem("");
    api<Me>("GET", "/me", { token }).then(setMe, (error) => {
      if (error instanceof ApiError && error.status === 401) expired();
      else setProblem(message(error));
    });
  }, [token, expired]);
  useEffect(load, [load]);
  const all = tabs(role, detail, (id) => {
    location.hash = id ? `patients/${id}` : "patients";
  });
  if (own)
    all.push([
      "account",
      "Account",
      () => <MyAccount onDeleted={() => onLeave("Your account is deleted.")} onRole={load} />,
    ]);
  const open = all.find(([id]) => id === tab) ?? all[0]!;
  return (
    <>
      <div className="head glass">
        <h1>{me ? `Hello, ${me.name}` : "Hello"}</h1>
        {own && role === "admin" ? (
          <p>This is the owner's account. All people and numbers are fictional.</p>
        ) : own ? (
          <p>
            This is your own demo account. Its visits and bills are cleared every night, and the account
            itself is deleted within two days.
            {role !== "patient" &&
              ` You work here as: ${ROLES.find(([id]) => id === role)?.[1].toLowerCase()}. All people and numbers are fictional.`}
          </p>
        ) : (
          <p>
            You are in the {ROLES.find(([id]) => id === role)?.[1].toLowerCase()} demo. All people and numbers
            are fictional.
          </p>
        )}
        <div className="row">
          <button className="btn glass small" onClick={() => onLeave()}>
            {own ? "Sign out" : "Log out or switch role"}
          </button>
        </div>
      </div>
      {(me || !own) && (
        <div className="tabs" role="group" aria-label="Sections">
          {all.map(([id, name]) => (
            <a
              key={id}
              className="btn glass"
              href={`#${id}`}
              aria-current={id === open[0] ? "page" : undefined}
            >
              {name}
            </a>
          ))}
        </div>
      )}
      {me ? (
        <ClinicContext value={{ token, role, me, onExpired: expired }}>
          <div key={open[0]}>{open[2]()}</div>
        </ClinicContext>
      ) : (
        <Loading problem={problem} retry={load} />
      )}
    </>
  );
}

function Login({ note, onEnter }: { note: string; onEnter: (value: Session) => void }) {
  const [busy, setBusy] = useState<Role | null>(null);
  const [problem, setProblem] = useState("");
  const [step, setStep] = useState<Step | null>(null);
  async function enter(role: Role) {
    setBusy(role);
    setProblem("");
    try {
      onEnter(await signIn(role));
    } catch (error) {
      setProblem(message(error));
      setBusy(null);
    }
  }
  if (step) return <Account first={step} onEnter={onEnter} onBack={() => setStep(null)} />;
  return (
    <>
      <div className="head glass">
        <h1>Choose a demo login</h1>
        <p>One click, no password. Please do not enter real patient details.</p>
        <p>Or try it with your own account, confirmed by a code in your email.</p>
        <div className="row">
          <button className="btn glass small" onClick={() => setStep("create")}>
            Create account
          </button>
          <button className="btn glass small" onClick={() => setStep("enter")}>
            Sign in
          </button>
        </div>
        <p role="alert" className="bad">
          {problem || note}
        </p>
      </div>
      <ul className="cards">
        {ROLES.map(([role, name, about]) => (
          <li className="glass solid" key={role}>
            <h2>{name}</h2>
            <p>{about}</p>
            <button className="btn main" disabled={busy !== null} onClick={() => enter(role)}>
              {busy === role ? "Opening…" : `Open as ${name.toLowerCase()}`}
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

function App() {
  const [current, setCurrent] = useState(session);
  const [note, setNote] = useState("");
  const leave = useCallback((reason = "") => {
    signOut();
    history.replaceState(null, "", location.pathname);
    setCurrent(null);
    setNote(reason);
  }, []);
  // Logging in or out shows a new screen, so start at its top.
  useEffect(() => {
    scrollTo({ top: 0, behavior: "instant" });
  }, [current]);
  return (
    <section className="band page">
      <div className="in">
        {current ? (
          <SignedIn key={current.token} current={current} onLeave={leave} />
        ) : (
          <Login note={note} onEnter={setCurrent} />
        )}
      </div>
    </section>
  );
}

mount(<App />, 0.5);
