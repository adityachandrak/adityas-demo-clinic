import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  type Appointment,
  type Doctor,
  type Service,
  session,
  signIn,
  type Slot,
} from "./api";
import { longDate, message, rupees, time } from "./format";
import { SlotPicker } from "./slots";

/** Books for the visitor's own account if they are signed in to one, and otherwise as the demo patient. */
async function book(slot: Slot, serviceId: string): Promise<Appointment> {
  const send = (token: string) =>
    api<Appointment>("POST", "/appointments", { token, body: { ...slot, serviceId } });
  const current = session();
  if (current?.role === "patient") {
    try {
      return await send(current.token);
    } catch (error) {
      if (current.own || !(error instanceof ApiError && error.status === 401)) throw error;
    }
  }
  return send((await signIn("patient")).token);
}

type Props = {
  services: Service[];
  doctors: Doctor[];
  serviceId: string;
  onService: (id: string) => void;
};

export function Booking({ services, doctors, serviceId, onService }: Props) {
  const [doctorId, setDoctorId] = useState("");
  const [slot, setSlot] = useState<Slot | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [booked, setBooked] = useState<Appointment | null>(null);
  const done = useRef<HTMLHeadingElement>(null);
  const service = services.find((item) => item.id === serviceId);
  const doctorName = (id: string) => doctors.find((doctor) => doctor.id === id)?.name;

  useEffect(() => {
    setSlot(null);
    setBooked(null);
  }, [serviceId]);
  useEffect(() => {
    if (booked) done.current?.focus();
  }, [booked]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!slot) return setProblem("Pick a time to finish.");
    setBusy(true);
    setProblem("");
    try {
      setBooked(await book(slot, serviceId));
    } catch (error) {
      const taken = error instanceof ApiError && error.status === 409;
      setProblem(
        message(error).startsWith("Someone else")
          ? "That time was just taken. Pick another one."
          : message(error),
      );
      if (taken) {
        setSlot(null);
        setRefresh(refresh + 1);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="book glass solid">
      <form onSubmit={submit}>
        <h2>Book a visit</h2>
        <label>
          Treatment
          <select value={serviceId} onChange={(event) => onService(event.target.value)}>
            {services.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}, from {rupees(item.startingPricePaise)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Dentist
          <select
            value={doctorId}
            onChange={(event) => {
              setDoctorId(event.target.value);
              setSlot(null);
            }}
          >
            <option value="">Any dentist</option>
            {doctors.map((doctor) => (
              <option key={doctor.id} value={doctor.id}>
                {doctor.name}
              </option>
            ))}
          </select>
        </label>
        {serviceId && (
          <SlotPicker
            serviceId={serviceId}
            doctorId={doctorId || undefined}
            chosen={slot}
            onChoose={(value) => {
              setSlot(value);
              setProblem("");
              setBooked(null);
            }}
            refresh={refresh}
          />
        )}
        <button className="btn main" disabled={busy || !serviceId || booked !== null}>
          {busy ? "Booking…" : "Confirm demo booking"}
        </button>
        <p role="alert" className="bad">
          {problem}
        </p>
      </form>
      <div className="sum">
        <h3 ref={done} tabIndex={-1}>
          {booked ? "Your demo visit is booked" : "Your visit"}
        </h3>
        <dl>
          <dt>Treatment</dt>
          <dd>{service?.name ?? "…"}</dd>
          <dt>When</dt>
          <dd>{slot ? `${longDate(slot.start)}, ${time(slot.start)}` : "Pick a time"}</dd>
          <dt>Dentist</dt>
          <dd>{doctorName(slot?.doctorId ?? doctorId) ?? "Any dentist"}</dd>
          <dt>Starts from</dt>
          <dd>{service ? rupees(service.startingPricePaise) : "…"}</dd>
        </dl>
        {booked && (
          <a className="btn" href="/app.html">
            See, move or cancel it
          </a>
        )}
        <p>
          This is a demo. You book as a fictional patient, the slot is really reserved in the database, and
          everything resets each night. No real appointment is made.
        </p>
      </div>
    </div>
  );
}
