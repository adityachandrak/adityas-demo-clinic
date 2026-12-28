import { useState } from "react";
import { api, type AutomationRun, type Message } from "../api";
import { clinicDate, dayFrom, shortDate, time } from "../format";
import { Act, FormButton, Loading, Panel, useClinic, useFresh, useServices } from "./ui";

const RULES = [
  ["A visit is booked, moved or cancelled", "The patient gets a message."],
  ["A booked time becomes free", "The first person on the waitlist gets an offer."],
  [
    "A visit is completed",
    "A draft bill is ready, the patient is thanked, and what the treatment used leaves the stock.",
  ],
  ["A patient does not come", "They are invited to book again."],
  [
    "A dentist gives medicine from our stock",
    "It is reserved, joins today's bill, and the front desk sees it.",
  ],
  ["A bill is paid", "The patient gets a receipt, and medicine on the bill leaves the stock for good."],
  [
    "Medicine is not collected or paid for 24 hours",
    "The morning work puts it back and takes it off the bill.",
  ],
  [
    "Stock falls to its reorder level",
    "A purchase order is drafted. An admin approves it, and Received puts it on the shelf.",
  ],
  ["Every morning at 8:31", "Reminders for tomorrow, unpaid bills after a week, and a summary by email."],
] as const;

const when = (iso: string) =>
  clinicDate(new Date(iso)) === clinicDate() ? time(iso) : `${shortDate(iso)}, ${time(iso)}`;

export function Messages() {
  const { data, problem, load } = useFresh<Message[]>("/messages", 10);
  const services = useServices();
  const [waiting, setWaiting] = useState("");
  if (!data) return <Loading problem={problem} retry={load} />;
  return (
    <>
      <Panel
        title="Messages"
        hint="Sent by the clinic's automation. In this demo they stay on this page; nothing goes to a phone or email."
      >
        {data.length === 0 && <p className="gap">No messages yet.</p>}
        <ul className="rows">
          {data.map((item) => (
            <li key={item.id}>
              <div className="what">
                <b>{item.title}</b>
                <span>{item.text}</span>
              </div>
              <span>{when(item.at)}</span>
            </li>
          ))}
        </ul>
      </Panel>
      <Panel
        title="Waitlist"
        hint="No good time on a day? Join the list. If someone cancels, a message appears above."
      >
        <FormButton
          label="Join the waitlist"
          save="Join"
          onSave={async ({ date, serviceId }, token) => {
            await api("POST", "/waitlist", { token, body: { date, serviceId } });
            const name = services.find((service) => service.id === serviceId)?.name;
            setWaiting(`You are on the list for ${name}, ${shortDate(date!)}.`);
          }}
        >
          <label>
            Treatment
            <select name="serviceId">
              {services.map((service) => (
                <option key={service.id} value={service.id}>
                  {service.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Day
            <input
              name="date"
              type="date"
              min={clinicDate()}
              max={dayFrom(60)}
              defaultValue={dayFrom(1)}
              required
            />
          </label>
        </FormButton>
        <p role="status" className="good gap">
          {waiting}
        </p>
      </Panel>
    </>
  );
}

export function Automation() {
  const { role } = useClinic();
  const { data, problem, load } = useFresh<AutomationRun[]>("/automations", 10);
  return (
    <>
      <Panel title="What runs by itself" hint="Real AWS events and a real clock. Nobody presses a button.">
        <ul className="rows tight">
          {RULES.map(([event, result]) => (
            <li key={event}>
              <div className="what">
                <b>{event}</b>
                <span>{result}</span>
              </div>
            </li>
          ))}
        </ul>
        {role === "admin" && (
          <div className="row">
            <Act
              label="Run the morning work now"
              work={async (token) => {
                await api("POST", "/automations/morning", { token });
              }}
            />
          </div>
        )}
      </Panel>
      {data ? (
        <Panel title="Today and yesterday" hint="New lines appear here within about ten seconds.">
          {data.length === 0 && (
            <p className="gap">Nothing yet. Book or cancel a visit as the patient, then look here.</p>
          )}
          <ul className="rows tight">
            {data.map((run) => (
              <li key={run.id}>
                <div className="what">
                  <b>{run.rule}</b>
                  <span>{run.text}</span>
                </div>
                <span>{when(run.at)}</span>
              </li>
            ))}
          </ul>
        </Panel>
      ) : (
        <Loading problem={problem} retry={load} />
      )}
    </>
  );
}
