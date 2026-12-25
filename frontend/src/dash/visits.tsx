import { useState } from "react";
import { api, type Appointment, type Slot } from "../api";
import { clinicDate, dayFrom, longDate, time } from "../format";
import { SlotPicker } from "../slots";
import {
  Act,
  byStart,
  isPast,
  Loading,
  Panel,
  Problem,
  useAction,
  useClinic,
  useData,
  useDoctors,
  VisitTag,
} from "./ui";

/** One visit of the signed-in patient, with move and cancel. */
function MyVisit({ visit, onChange }: { visit: Appointment; onChange: () => Promise<void> }) {
  const [mode, setMode] = useState<"view" | "move" | "cancel">("view");
  const [slot, setSlot] = useState<Slot | null>(null);
  const [refresh, setRefresh] = useState(0);
  const { busy, problem, run } = useAction();
  const doctor = useDoctors().find((item) => item.id === visit.doctorId)?.name;
  const changeable = visit.status === "booked" && !isPast(visit);

  async function save(body: { start: string } | { status: "cancelled" }) {
    const saved = await run(async (token) => {
      await api("PATCH", `/appointments/${visit.id}`, { token, body });
      await onChange();
    });
    setSlot(null);
    if (saved) setMode("view");
    else setRefresh(refresh + 1);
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
      <VisitTag visit={visit} />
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
      {problem && (
        <div className="wide">
          <Problem text={problem} />
        </div>
      )}
    </li>
  );
}

export function MyVisits() {
  const { data, problem, load } = useData<Appointment[]>("/appointments");
  if (!data) return <Loading problem={problem} retry={load} />;
  const isNext = (visit: Appointment) => visit.status === "booked" && !isPast(visit);
  const next = data.filter(isNext).sort(byStart);
  const earlier = data.filter((visit) => !isNext(visit)).slice(0, 8);
  const list = (visits: Appointment[]) => (
    <ul className="rows">
      {visits.map((visit) => (
        <MyVisit key={visit.id} visit={visit} onChange={load} />
      ))}
    </ul>
  );
  return (
    <>
      <Panel title="Your next visits">
        {next.length ? list(next) : <p>Nothing booked yet.</p>}
        <div className="row">
          <a className="btn main" href="/#book">
            Book a visit
          </a>
        </div>
      </Panel>
      {earlier.length > 0 && <Panel title="Earlier">{list(earlier)}</Panel>}
    </>
  );
}

/** The clinic's day. Doctors first see their own patients. */
export function DayView({ onOpen }: { onOpen?: (patientId: string) => void }) {
  const { role, me } = useClinic();
  const [day, setDay] = useState(clinicDate());
  const [mine, setMine] = useState(role === "doctor");
  const { data, problem, load } = useData<Appointment[]>(
    `/appointments?date=${day}${mine ? `&doctorId=${me.staffId}` : ""}`,
  );
  const doctors = useDoctors();
  const visits = data?.filter((visit) => visit.status !== "cancelled").sort(byStart);
  const change = (visit: Appointment, status: string) => async (token: string) => {
    await api("PATCH", `/appointments/${visit.id}`, { token, body: { status } });
    await load();
  };
  const count = (status: Appointment["status"]) =>
    visits?.filter((visit) => visit.status === status).length ?? 0;
  return (
    <>
      <Panel title={day === clinicDate() ? "Today at the clinic" : longDate(`${day}T12:00:00+05:30`)}>
        <div className="tools">
          <label>
            Day
            <input
              type="date"
              value={day}
              min={dayFrom(-14)}
              max={dayFrom(60)}
              onChange={(event) => event.target.value && setDay(event.target.value)}
            />
          </label>
          {role === "doctor" && (
            <label className="check">
              <input type="checkbox" checked={mine} onChange={(event) => setMine(event.target.checked)} />
              Only my patients
            </label>
          )}
        </div>
        {visits && visits.length > 0 && (
          <dl className="facts">
            {(
              [
                ["Still to come", count("booked")],
                ["In the clinic", count("checked_in")],
                ["Completed", count("completed")],
                ["Missed", count("no_show")],
              ] as const
            ).map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        )}
        {visits?.length === 0 && (
          <p className="gap">No visits on this day. The clinic is closed on Sundays.</p>
        )}
        <ul className="rows">
          {visits?.map((visit) => (
            <li key={visit.id}>
              <div className="what">
                <b>
                  {time(visit.start)}, {visit.patientName}
                </b>
                <span>
                  {visit.serviceName}
                  {!mine && `, ${doctors.find((doctor) => doctor.id === visit.doctorId)?.name ?? ""}`}
                </span>
              </div>
              <VisitTag visit={visit} />
              {onOpen && (
                <button className="btn glass small" onClick={() => onOpen(visit.patientId)}>
                  Open record
                </button>
              )}
              {visit.status === "booked" && day <= clinicDate() && (
                <>
                  <Act label="Check in" primary work={change(visit, "checked_in")} />
                  {isPast(visit) && <Act label="Missed" work={change(visit, "no_show")} />}
                </>
              )}
              {visit.status === "checked_in" && (
                <Act label="Complete" primary work={change(visit, "completed")} />
              )}
            </li>
          ))}
        </ul>
      </Panel>
      {!data && <Loading problem={problem} retry={load} />}
    </>
  );
}
