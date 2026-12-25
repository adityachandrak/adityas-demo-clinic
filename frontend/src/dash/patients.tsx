import { useDeferredValue, useState } from "react";
import { api, type Patient, type Slot } from "../api";
import { clinicDate, longDate, shortDate, time } from "../format";
import { SlotPicker } from "../slots";
import { Record } from "./record";
import { FormButton, Loading, Panel, Problem, useAction, useClinic, useData, useServices } from "./ui";

export const phoneNumber = (typed: string) => `+91${typed.replace(/\D/g, "").slice(-10)}`;
export const PHONE = "(\\+?91[ \\-]?)?[6-9]\\d{4}[ \\-]?\\d{5}";

function BookFor({ patient }: { patient: Patient }) {
  const services = useServices();
  const [serviceId, setServiceId] = useState("");
  const [slot, setSlot] = useState<Slot | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [done, setDone] = useState("");
  const { busy, problem, run } = useAction();
  async function book() {
    if (!slot) return;
    const body = { ...slot, serviceId, patientId: patient.id };
    if (await run((token) => api("POST", "/appointments", { token, body }))) {
      setDone(`Booked for ${longDate(slot.start)}, ${time(slot.start)}.`);
    }
    setSlot(null);
    setRefresh(refresh + 1);
  }
  return (
    <Panel title="Book a visit">
      <label>
        Treatment
        <select
          value={serviceId}
          onChange={(event) => {
            setServiceId(event.target.value);
            setSlot(null);
            setDone("");
          }}
        >
          <option value="">Choose a treatment</option>
          {services.map((service) => (
            <option key={service.id} value={service.id}>
              {service.name}
            </option>
          ))}
        </select>
      </label>
      {serviceId && (
        <div className="stack">
          <SlotPicker
            serviceId={serviceId}
            chosen={slot}
            onChoose={(value) => {
              setSlot(value);
              if (value) setDone("");
            }}
            refresh={refresh}
          />
          <div className="row">
            <button className="btn main small" disabled={busy || !slot} onClick={book}>
              {busy ? "Booking…" : slot ? `Book ${time(slot.start)}` : "Pick a time"}
            </button>
          </div>
        </div>
      )}
      <p role="status" className="good">
        {done}
      </p>
      <Problem text={problem} />
    </Panel>
  );
}

function PatientPage({ id, onBack }: { id: string; onBack: () => void }) {
  const { role } = useClinic();
  const { data: patient, problem, load } = useData<Patient>(`/patients/${id}`);
  if (!patient) return <Loading problem={problem} retry={load} />;
  return (
    <>
      <Panel title={patient.name}>
        <p>
          Born {shortDate(patient.dateOfBirth)}. {patient.phone}
          {patient.email && `, ${patient.email}`}
        </p>
        {patient.allergyAlert && <p className="bad gap">Allergy alert: {patient.allergyAlert}</p>}
        <div className="row">
          <button className="btn glass small" onClick={onBack}>
            Back to all patients
          </button>
        </div>
      </Panel>
      {role === "staff" ? <BookFor patient={patient} /> : <Record patientId={id} patient={patient} />}
    </>
  );
}

export function Patients({ open, onOpen }: { open: string; onOpen: (id: string) => void }) {
  const { role } = useClinic();
  const [typed, setTyped] = useState("");
  const name = useDeferredValue(typed.trim());
  const { data, problem, load } = useData<Patient[]>("/patients");
  if (open) return <PatientPage key={open} id={open} onBack={() => onOpen("")} />;
  if (!data) return <Loading problem={problem} retry={load} />;
  const found = data.filter((patient) => patient.name.toLowerCase().includes(name.toLowerCase()));
  return (
    <Panel title="Patients">
      <div className="tools">
        <label>
          Search by name
          <input type="search" value={typed} onChange={(event) => setTyped(event.target.value)} />
        </label>
      </div>
      {role !== "doctor" && (
        <FormButton
          label="Add a patient"
          save="Save patient"
          hint="Use made-up details only. Every visitor of this demo can see them until the nightly reset."
          onSave={async (values, token) => {
            const body = { ...values, phone: phoneNumber(values.phone!) };
            const added = await api<Patient>("POST", "/patients", { token, body });
            onOpen(added.id);
          }}
        >
          <label>
            Name
            <input name="name" maxLength={80} required autoFocus />
          </label>
          <label>
            Mobile number in India
            <input
              name="phone"
              type="tel"
              pattern={PHONE}
              title="10 digits"
              defaultValue="90000 00000"
              required
            />
          </label>
          <label>
            Date of birth
            <input name="dateOfBirth" type="date" min="1920-01-01" max={clinicDate()} required />
          </label>
        </FormButton>
      )}
      {found.length === 0 && <p className="gap">No patient with this name.</p>}
      <ul className="rows">
        {found.map((patient) => (
          <li key={patient.id}>
            <div className="what">
              <b>{patient.name}</b>
              <span>{patient.phone}</span>
            </div>
            {patient.allergyAlert && <span className="tag warn">Allergy: {patient.allergyAlert}</span>}
            <button className="btn glass small" onClick={() => onOpen(patient.id)}>
              {role === "staff" ? "Open and book" : "Open record"}
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
