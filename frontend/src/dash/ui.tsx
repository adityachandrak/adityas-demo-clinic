import {
  createContext,
  type FormEvent,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { api, ApiError, type Appointment, type Doctor, type Me, type Role, type Service } from "../api";
import { message } from "../format";

export type Clinic = { token: string; role: Role; me: Me; onExpired: () => void };
export const ClinicContext = createContext<Clinic | null>(null);

export function useClinic(): Clinic {
  const clinic = useContext(ClinicContext);
  if (!clinic) throw new Error("This part of the page needs a signed-in user.");
  return clinic;
}

/** Loads data for the signed-in user. An expired token ends the session. An empty path loads nothing. */
export function useData<T>(path: string) {
  const { token, onExpired } = useClinic();
  const [state, setState] = useState<{ path: string; data: T | null; problem: string }>();
  const newest = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const turn = ++newest.current;
    const show = (data: T | null, problem: string) =>
      turn === newest.current &&
      setState((old) => ({ path, data: data ?? (old?.path === path ? old.data : null), problem }));
    try {
      show(await api<T>("GET", path, { token }), "");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onExpired();
      else show(null, message(error));
    }
  }, [path, token, onExpired]);
  useEffect(() => void load(), [load]);
  const current = state?.path === path ? state : undefined;
  return { data: current?.data ?? null, problem: current?.problem ?? "", load };
}

/** Data that others change too: it looks again every few seconds, and at once when the visitor comes back to the tab. */
export function useFresh<T>(path: string, seconds: number) {
  const state = useData<T>(path);
  const { load } = state;
  useEffect(() => {
    const look = () => document.visibilityState === "visible" && void load();
    const timer = setInterval(look, seconds * 1000);
    document.addEventListener("visibilitychange", look);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [load, seconds]);
  return state;
}

/** Runs one change at a time and keeps its error message. */
export function useAction() {
  const { token, onExpired } = useClinic();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  async function run(work: (token: string) => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setProblem("");
    try {
      await work(token);
      return true;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onExpired();
      else setProblem(message(error));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, problem, run };
}

const lists = new Map<string, Promise<unknown>>();
/** Services and doctors barely change, so one request serves the whole visit. */
function usePublicList<T>(path: string): T[] {
  const [items, setItems] = useState<T[]>([]);
  useEffect(() => {
    if (!lists.has(path)) {
      const request = api<T[]>("GET", path);
      lists.set(path, request);
      request.catch(() => lists.delete(path));
    }
    (lists.get(path) as Promise<T[]>).then(setItems, () => {});
  }, [path]);
  return items;
}
export const useServices = () => usePublicList<Service>("/services");
export const useDoctors = () => usePublicList<Doctor>("/doctors");

export function Panel({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="panel glass solid">
      <h2>{title}</h2>
      {hint && <p className="hint">{hint}</p>}
      {children}
    </section>
  );
}

export function Loading({ problem, retry }: { problem: string; retry?: () => void }) {
  return (
    <div className="panel glass solid" role="status">
      <p className={problem ? "bad" : ""}>{problem || "Loading…"}</p>
      {problem && retry && (
        <div className="row">
          <button className="btn glass small" onClick={retry}>
            Try again
          </button>
        </div>
      )}
    </div>
  );
}

export const Problem = ({ text }: { text: string }) => (
  <p role="alert" className="bad">
    {text}
  </p>
);

/** A button that opens a small form in place. The form closes after a successful save. */
export function FormButton({
  label,
  save,
  hint,
  children,
  onSave,
  plain,
}: {
  label: string;
  save: string;
  hint?: string;
  children: ReactNode;
  plain?: boolean;
  onSave: (values: Record<string, string>, token: string) => Promise<unknown>;
}) {
  const [open, setOpen] = useState(false);
  const { busy, problem, run } = useAction();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    if (await run((token) => onSave(values, token))) setOpen(false);
  }
  if (!open) {
    return (
      <div className="row">
        <button className={`btn small ${plain ? "glass" : "main"}`} onClick={() => setOpen(true)}>
          {label}
        </button>
      </div>
    );
  }
  return (
    <form className="inline" onSubmit={submit} aria-label={label}>
      <h3>{label}</h3>
      {hint && <p className="hint">{hint}</p>}
      <div className="fields">{children}</div>
      <div className="row">
        <button className="btn main small" disabled={busy}>
          {busy ? "Saving…" : save}
        </button>
        <button type="button" className="btn glass small" disabled={busy} onClick={() => setOpen(false)}>
          Close
        </button>
      </div>
      <Problem text={problem} />
    </form>
  );
}

/** A small button for one change, such as "Check in". */
export function Act({
  label,
  work,
  primary,
}: {
  label: string;
  work: (token: string) => Promise<unknown>;
  primary?: boolean;
}) {
  const { busy, problem, run } = useAction();
  return (
    <>
      <button className={`btn small ${primary ? "main" : "glass"}`} disabled={busy} onClick={() => run(work)}>
        {busy ? "Saving…" : label}
      </button>
      {problem && (
        <div className="wide">
          <Problem text={problem} />
        </div>
      )}
    </>
  );
}

const STATUS: Record<Appointment["status"], string> = {
  booked: "Booked",
  checked_in: "Checked in",
  completed: "Completed",
  cancelled: "Cancelled",
  no_show: "Missed",
};

/** A booked visit whose time has gone by is shown as such, not as if it were still ahead. */
export const isPast = (visit: Appointment) => Date.parse(visit.start) < Date.now();
export function VisitTag({ visit }: { visit: Appointment }) {
  const late = visit.status === "booked" && isPast(visit);
  return (
    <span className={`tag ${late ? "warn" : visit.status}`}>
      {late ? "Not checked in" : STATUS[visit.status]}
    </span>
  );
}

export const byStart = (a: { start: string }, b: { start: string }) =>
  Date.parse(a.start) - Date.parse(b.start);

/** Prints one part of the page. The browser can also save it as a PDF. */
export function PrintButton({ target }: { target: string }) {
  return (
    <button
      className="btn glass small"
      onClick={() => {
        const element = document.getElementById(target);
        if (!element) return;
        element.classList.add("printed");
        document.body.classList.add("printing");
        window.print();
        element.classList.remove("printed");
        document.body.classList.remove("printing");
      }}
    >
      Print or save PDF
    </button>
  );
}
