import { useCallback, useEffect, useState } from "react";
import {
  api,
  ApiError,
  type Appointment,
  type Doctor,
  type FinanceReport,
  type Me,
  type Role,
  session,
  type Session,
  signIn,
  signOut,
  type Slot,
} from "./api";
import { clinicDate, longDate, message, rupees, time } from "./format";
import { mount } from "./layout";
import { SlotPicker } from "./slots";

const ROLES: [Role, string, string][] = [
  ["patient", "Patient", "See your visits, move one or cancel it."],
  ["staff", "Front desk", "See everyone booked today."],
  ["doctor", "Doctor", "See today's patients."],
  ["accountant", "Accountant", "See this month's income and expenses."],
  ["admin", "Admin", "See the day and the month together."],
];
const STATUS: Record<Appointment["status"], string> = {
  booked: "Booked",
  checked_in: "Checked in",
  completed: "Completed",
  cancelled: "Cancelled",
  no_show: "Missed",
};

/** Loads data for the signed-in user. An expired token ends the session. */
function useData<T>(path: string, token: string, onExpired: () => void) {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState("");
  const load = useCallback(async () => {
    try {
      setData(await api<T>("GET", path, { token }));
      setProblem("");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onExpired();
      else setProblem(message(error));
    }
  }, [path, token, onExpired]);
  useEffect(() => void load(), [load]);
  return { data, problem, load };
}

type ViewProps = { token: string; onExpired: () => void };

function Visit({
  visit,
  doctor,
  token,
  onChange,
}: {
  visit: Appointment;
  doctor?: string;
  token: string;
  onChange: () => Promise<void>;
}) {
  const [mode, setMode] = useState<"view" | "move" | "cancel">("view");
  const [slot, setSlot] = useState<Slot | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [refresh, setRefresh] = useState(0);
  const changeable = visit.status === "booked" && Date.parse(visit.start) > Date.now();

  async function save(body: { start: string } | { status: "cancelled" }) {
    setBusy(true);
    setProblem("");
    try {
      await api("PATCH", `/appointments/${visit.id}`, { token, body });
      await onChange();
      setMode("view");
      setSlot(null);
    } catch (error) {
      setProblem(message(error));
      setSlot(null);
      setRefresh(refresh + 1);
    } finally {
      setBusy(false);
    }
  }

  return (
    <li>
      <div className="what">
        <b>{visit.serviceName}</b>
        <span>
          {longDate(visit.start)}, {time(visit.start)}
          {doctor && ` with ${doctor}`}
        </span>
      </div>
      <span className="tag">{STATUS[visit.status]}</span>
      {changeable && mode === "view" && (
        <>
          <button className="btn glass small" onClick={() => setMode("move")}>
            Move
          </button>
          <button className="btn glass small" onClick={() => setMode("cancel")}>
            Cancel visit
          </button>
        </>
      )}
      {mode === "cancel" && (
        <div className="wide row">
          <button className="btn main small" disabled={busy} onClick={() => save({ status: "cancelled" })}>
            {busy ? "Cancelling…" : "Yes, cancel this visit"}
          </button>
          <button className="btn glass small" disabled={busy} onClick={() => setMode("view")}>
            Keep it
          </button>
        </div>
      )}
      {mode === "move" && (
        <div className="wide">
          <SlotPicker
            serviceId={visit.serviceId}
            doctorId={visit.doctorId}
            chosen={slot}
            onChoose={setSlot}
            refresh={refresh}
          />
          <div className="row">
            <button
              className="btn main small"
              disabled={busy || !slot}
              onClick={() => slot && save({ start: slot.start })}
            >
              {busy ? "Moving…" : slot ? `Move to ${time(slot.start)}` : "Pick a new time"}
            </button>
            <button className="btn glass small" disabled={busy} onClick={() => setMode("view")}>
              Keep the old time
            </button>
          </div>
        </div>
      )}
      <p role="alert" className="bad">
        {problem}
      </p>
    </li>
  );
}

function PatientView({ token, onExpired }: ViewProps) {
  const { data, problem, load } = useData<Appointment[]>("/appointments", token, onExpired);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  useEffect(() => {
    api<Doctor[]>("GET", "/doctors").then(setDoctors, () => {});
  }, []);
  const name = (id: string) => doctors.find((doctor) => doctor.id === id)?.name;
  const isNext = (visit: Appointment) => visit.status === "booked" && Date.parse(visit.start) > Date.now();
  const next = data?.filter(isNext).sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
  const earlier = data?.filter((visit) => !isNext(visit)).slice(0, 8);
  const list = (visits: Appointment[]) => (
    <ul className="rows">
      {visits.map((visit) => (
        <Visit key={visit.id} visit={visit} doctor={name(visit.doctorId)} token={token} onChange={load} />
      ))}
    </ul>
  );
  if (!data || !next || !earlier) return <Loading problem={problem} />;
  return (
    <>
      <section className="panel glass solid">
        <h2>Your next visits</h2>
        {next.length ? list(next) : <p>Nothing booked yet.</p>}
        <div className="row">
          <a className="btn main" href="/#book">
            Book a visit
          </a>
        </div>
      </section>
      {earlier.length > 0 && (
        <section className="panel glass solid">
          <h2>Earlier</h2>
          {list(earlier)}
        </section>
      )}
    </>
  );
}

function TodayView({ token, onExpired }: ViewProps) {
  const { data, problem } = useData<Appointment[]>("/appointments", token, onExpired);
  if (!data) return <Loading problem={problem} />;
  const visits = data
    .filter((visit) => visit.status !== "cancelled")
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
  return (
    <section className="panel glass solid">
      <h2>Today at the clinic</h2>
      {visits.length === 0 && <p>No visits today. The clinic is closed on Sundays.</p>}
      <ul className="rows">
        {visits.map((visit) => (
          <li key={visit.id}>
            <div className="what">
              <b>
                {time(visit.start)}, {visit.patientName}
              </b>
              <span>{visit.serviceName}</span>
            </div>
            <span className="tag">{STATUS[visit.status]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function MonthView({ token, onExpired }: ViewProps) {
  const path = `/reports/finance?month=${clinicDate().slice(0, 7)}`;
  const { data, problem } = useData<FinanceReport>(path, token, onExpired);
  if (!data) return <Loading problem={problem} />;
  return (
    <section className="panel glass solid">
      <h2>This month</h2>
      <dl className="facts">
        {(
          [
            ["Income", data.revenuePaise],
            ["Still to collect", data.outstandingPaise],
            ["Expenses", data.expensesPaise],
            ["Profit", data.profitPaise],
          ] as const
        ).map(([label, paise]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{rupees(paise)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Loading({ problem }: { problem: string }) {
  return (
    <p className={`panel glass solid ${problem ? "bad" : ""}`} role="status">
      {problem || "Loading…"}
    </p>
  );
}

function SignedIn({ current, onLeave }: { current: Session; onLeave: (note?: string) => void }) {
  const expired = useCallback(() => onLeave("Your demo session ended. Choose a role again."), [onLeave]);
  const { data: me } = useData<Me>("/me", current.token, expired);
  const { role, token } = current;
  const view = { token, onExpired: expired };
  return (
    <>
      <div className="head glass">
        <h1>{me ? `Hello, ${me.name}` : "Hello"}</h1>
        <p>
          You are in the {ROLES.find(([id]) => id === role)?.[1].toLowerCase()} demo. All people and numbers
          are fictional.
        </p>
        <div className="row">
          <button className="btn glass small" onClick={() => onLeave()}>
            Log out or switch role
          </button>
        </div>
      </div>
      {role === "patient" && <PatientView {...view} />}
      {(role === "staff" || role === "doctor" || role === "admin") && <TodayView {...view} />}
      {(role === "accountant" || role === "admin") && <MonthView {...view} />}
      {role !== "patient" && (
        <p className="panel glass solid">The full dashboard for this role is being built.</p>
      )}
    </>
  );
}

function Login({ note, onEnter }: { note: string; onEnter: (value: Session) => void }) {
  const [busy, setBusy] = useState<Role | null>(null);
  const [problem, setProblem] = useState("");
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
  return (
    <>
      <div className="head glass">
        <h1>Choose a demo login</h1>
        <p>One click, no password. Please do not enter real patient details.</p>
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
