import { type ChangeEvent, useState } from "react";
import {
  api,
  type ClinicalRecord,
  type Patient,
  type Report,
  type StockItem,
  type ToothStatus,
  type UploadLink,
} from "../api";
import { rupees, shortDate } from "../format";
import {
  FormButton,
  Loading,
  Panel,
  PrintButton,
  Problem,
  useAction,
  useClinic,
  useData,
  useDoctors,
} from "./ui";

const TEETH: [ToothStatus, string, string][] = [
  ["healthy", "", "Healthy"],
  ["decayed", "D", "Decayed"],
  ["filled", "F", "Filled"],
  ["root_canal", "R", "Root canal"],
  ["crown", "C", "Crown"],
  ["implant", "I", "Implant"],
  ["missing", "×", "Missing"],
];
const label = (status: ToothStatus) => TEETH.find(([id]) => id === status)![2];
const down = [8, 7, 6, 5, 4, 3, 2, 1];
const up = [...down].reverse();
// As the dentist sees it: the patient's right side is on the left.
const QUARTERS: [number, string, number[]][] = [
  [1, "Upper right", down],
  [2, "Upper left", up],
  [4, "Lower right", down],
  [3, "Lower left", up],
];

function ToothChart({ record, onChange }: { record: ClinicalRecord; onChange: () => Promise<void> }) {
  const { role } = useClinic();
  const [tooth, setTooth] = useState("");
  const { busy, problem, run } = useAction();
  const status = (id: string) => record.teeth.find((item) => item.tooth === id)?.status ?? "healthy";
  const edit = role === "doctor";
  return (
    <Panel
      title="Dental chart"
      hint={edit ? "Choose a tooth to change it." : "Choose a tooth to see its state."}
    >
      <div className="mouth">
        {QUARTERS.map(([quarter, name, numbers]) => (
          <div key={quarter} role="group" aria-label={name}>
            <p className="group">{name}</p>
            <div className="teeth">
              {numbers.map((number) => {
                const id = `${quarter}${number}`;
                return (
                  <button
                    key={id}
                    className={`tooth ${status(id)}`}
                    aria-pressed={tooth === id}
                    onClick={() => setTooth(id)}
                  >
                    <b aria-hidden="true">{TEETH.find(([item]) => item === status(id))![1]}</b>
                    <span>
                      <span className="off-screen">Tooth </span>
                      {id}
                      <span className="off-screen">, {label(status(id))}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      <ul className="legend">
        {TEETH.slice(1).map(([id, letter, name]) => (
          <li key={id}>
            <i className={`tooth ${id}`}>{letter}</i>
            {name}
          </li>
        ))}
      </ul>
      <div aria-live="polite">
        {tooth && (
          <p className="gap">
            <b>Tooth {tooth}:</b> {label(status(tooth))}
          </p>
        )}
      </div>
      {tooth && edit && (
        <div className="row">
          {TEETH.map(([id, , name]) => (
            <button
              key={id}
              className="btn glass small"
              disabled={busy}
              aria-pressed={status(tooth) === id}
              onClick={() =>
                run(async (token) => {
                  await api("PUT", `/patients/${record.patientId}/teeth/${tooth}`, {
                    token,
                    body: { status: id },
                  });
                  await onChange();
                })
              }
            >
              {name}
            </button>
          ))}
        </div>
      )}
      <Problem text={problem} />
    </Panel>
  );
}

const TYPES = ["application/pdf", "image/jpeg", "image/png"];

function Reports({ record, onChange }: { record: ClinicalRecord; onChange: () => Promise<void> }) {
  const { role } = useClinic();
  const { busy, problem, run } = useAction();
  const base = `/patients/${record.patientId}`;

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    await run(async (token) => {
      if (!TYPES.includes(file.type)) throw new Error("Choose a PDF, JPG or PNG file.");
      if (file.size > 4 * 1024 * 1024) throw new Error("Choose a file smaller than 4 MB.");
      const body = { contentType: file.type, sizeBytes: file.size };
      const link = await api<UploadLink>("POST", `${base}/uploads`, { token, body });
      const form = new FormData();
      for (const [name, value] of Object.entries(link.fields)) form.append(name, value);
      form.append("file", file);
      const sent = await fetch(link.url, { method: "POST", body: form }).catch(() => null);
      if (!sent?.ok) throw new Error("The file could not be sent. Check your connection and try again.");
      await api("PUT", `${base}/uploads/${link.id}`, { token });
      await onChange();
    });
    input.value = "";
  }
  const open = (report: Report) =>
    run(async (token) => {
      const { url } = await api<{ url: string }>("GET", `${base}/reports/${report.id}`, { token });
      location.assign(url);
    });

  return (
    <Panel title="Reports">
      {record.reports.length === 0 && <p>No reports yet.</p>}
      <ul className="rows">
        {record.reports.map((report) => (
          <li key={report.id}>
            <div className="what">
              <b>{report.title}</b>
              <span>{shortDate(report.createdAt)}</span>
            </div>
            {report.canOpen ? (
              <button className="btn glass small" disabled={busy} onClick={() => open(report)}>
                Download
              </button>
            ) : (
              <span className="tag">Received, kept private</span>
            )}
          </li>
        ))}
      </ul>
      {role !== "admin" && (
        <label className="upload">
          {busy ? "Working…" : "Add a report"}
          <input type="file" accept=".pdf,.jpg,.jpeg,.png" disabled={busy} onChange={upload} />
          <span className="hint">
            PDF, JPG or PNG up to 4 MB. Please use a sample file, not a real medical report. Nobody can open
            it here, and it is deleted within two days.
          </span>
        </label>
      )}
      <Problem text={problem} />
    </Panel>
  );
}

/** Either a medicine to buy elsewhere, or one from our own stock, which is reserved and billed at once. */
function MedicineFields() {
  const { data } = useData<StockItem[]>("/stock");
  const [ours, setOurs] = useState("");
  const free = (item: StockItem) => item.quantity - item.reserved;
  return (
    <>
      <label>
        Who gives it
        <select name="stockItemId" value={ours} onChange={(event) => setOurs(event.target.value)}>
          <option value="">The patient buys it elsewhere</option>
          {data
            ?.filter((item) => item.pricePaise && free(item) > 0)
            .map((item) => (
              <option key={item.id} value={item.id}>
                The clinic: {item.name}, {rupees(item.pricePaise!)} a {item.unit}, {free(item)} free
              </option>
            ))}
        </select>
      </label>
      {ours ? (
        <label>
          Quantity
          <input name="quantity" type="number" min={1} max={20} defaultValue={1} required />
        </label>
      ) : (
        <label>
          Medicine
          <input name="name" maxLength={200} required />
        </label>
      )}
    </>
  );
}

/** The full clinical record. Patients and Admin read it, doctors also write. */
export function Record({ patientId, patient }: { patientId: string; patient?: Patient | null }) {
  const { role } = useClinic();
  const { data: record, problem, load } = useData<ClinicalRecord>(`/patients/${patientId}/record`);
  const doctors = useDoctors();
  const name = (id: string) => doctors.find((doctor) => doctor.id === id)?.name ?? "Demo doctor";
  if (!record) return <Loading problem={problem} retry={load} />;
  const base = `/patients/${patientId}`;
  return (
    <>
      <Panel title="Allergies">
        <p className={record.allergies.length ? "bad" : ""}>
          {record.allergies.join(", ") || "None recorded."}
        </p>
      </Panel>
      <ToothChart record={record} onChange={load} />
      <Panel title="Notes">
        <ul className="rows">
          {record.notes.map((note) => (
            <li key={note.id}>
              <div className="what">
                <b className="pre">{note.text}</b>
                <span>
                  {name(note.authorId)}, {shortDate(note.createdAt)}
                </span>
              </div>
            </li>
          ))}
        </ul>
        {record.notes.length === 0 && <p>No notes yet.</p>}
        {role === "doctor" && (
          <FormButton
            label="Add a note"
            save="Save note"
            hint="Other visitors of this demo can read it until the nightly reset."
            onSave={async ({ text }, token) => {
              await api("POST", `${base}/notes`, { token, body: { text } });
              await load();
            }}
          >
            <label className="full">
              Note
              <textarea name="text" maxLength={4000} required autoFocus />
            </label>
          </FormButton>
        )}
      </Panel>
      <Panel title="Prescriptions">
        {record.prescriptions.length === 0 && <p>No prescriptions yet.</p>}
        <ul className="rows">
          {record.prescriptions.map((item) => (
            <li key={item.id} id={`rx-${item.id}`}>
              <div className="what">
                <p className="paper">Aditya's Dental Clinic. Portfolio demo, not a real prescription.</p>
                {patient && <p className="paper">Patient: {patient.name}</p>}
                {item.medicines.map((medicine) => (
                  <b key={medicine.name}>
                    {medicine.name}, {medicine.days} days
                    <span>
                      {medicine.dosage}
                      {medicine.quantity && `. ${medicine.quantity} from the clinic, on the bill`}
                    </span>
                  </b>
                ))}
                <span>
                  {name(item.doctorId)}, {shortDate(item.createdAt)}
                </span>
              </div>
              <PrintButton target={`rx-${item.id}`} />
            </li>
          ))}
        </ul>
        {role === "doctor" && (
          <FormButton
            label="Write a prescription"
            save="Save prescription"
            hint={`Demo only, never for real use.${
              record.allergies.length ? ` This patient is allergic to ${record.allergies.join(", ")}.` : ""
            }`}
            onSave={async ({ name: medicine, stockItemId, quantity, dosage, days }, token) => {
              // The server puts in the name of a medicine from our stock.
              const what = stockItemId
                ? { name: "From our stock", stockItemId, quantity: Number(quantity) }
                : { name: medicine };
              const medicines = [{ ...what, dosage, days: Number(days) }];
              await api("POST", `${base}/prescriptions`, { token, body: { medicines } });
              await load();
            }}
          >
            <MedicineFields />
            <label>
              How to take it
              <input name="dosage" maxLength={200} required />
            </label>
            <label>
              Days
              <input name="days" type="number" min={1} max={90} defaultValue={5} required />
            </label>
          </FormButton>
        )}
      </Panel>
      <Reports record={record} onChange={load} />
    </>
  );
}

export function MyRecord() {
  const { me } = useClinic();
  const { data } = useData<Patient>(me.patientId ? `/patients/${me.patientId}` : "");
  return me.patientId ? <Record patientId={me.patientId} patient={data} /> : <p>No record is linked.</p>;
}
