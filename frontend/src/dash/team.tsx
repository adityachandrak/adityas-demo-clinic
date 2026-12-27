import { useState } from "react";
import {
  api,
  type Application,
  type AuditEntry,
  type Job,
  type LeaveRequest,
  type RoleRequest,
  type Shift,
  type StaffMember,
} from "../api";
import { clinicDate, dayFrom, JOBS, longDate, shortDate, time, words } from "../format";
import { Act, byStart, FormButton, Loading, Panel, Problem, useAction, useClinic, useData } from "./ui";

function Roster({ title }: { title: string }) {
  const { role } = useClinic();
  const { data, problem, load } = useData<Shift[]>(`/roster?from=${clinicDate()}&to=${dayFrom(6)}`);
  const { data: staff } = useData<StaffMember[]>(role === "admin" ? "/staff" : "");
  if (!data) return <Loading problem={problem} retry={load} />;
  const days = [...new Set(data.map((shift) => clinicDate(new Date(shift.start))))].sort();
  return (
    <Panel title={title} hint="The next seven days.">
      {staff && (
        <FormButton
          label="Add a shift"
          save="Save shift"
          onSave={async ({ staffId, day, from, to }, token) => {
            const body = { staffId, start: `${day}T${from}:00+05:30`, end: `${day}T${to}:00+05:30` };
            await api("POST", "/shifts", { token, body });
            await load();
          }}
        >
          <label>
            Person
            <select name="staffId">
              {staff.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Day
            <input name="day" type="date" min={clinicDate()} defaultValue={dayFrom(1)} required />
          </label>
          <label>
            From
            <input name="from" type="time" defaultValue="10:00" required />
          </label>
          <label>
            To
            <input name="to" type="time" defaultValue="18:00" required />
          </label>
        </FormButton>
      )}
      {days.length === 0 && <p className="gap">No shifts planned.</p>}
      <ul className="rows">
        {days.map((day) => (
          <li key={day}>
            <div className="what">
              <b>{longDate(`${day}T12:00:00+05:30`)}</b>
              {data
                .filter((shift) => clinicDate(new Date(shift.start)) === day)
                .sort(byStart)
                .map((shift) => (
                  <span key={shift.staffId}>
                    {time(shift.start)} to {time(shift.end)}
                    {role === "admin" && `, ${shift.staffName}`}
                  </span>
                ))}
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Leave() {
  const { role } = useClinic();
  const { data, problem, load } = useData<LeaveRequest[]>("/leave-requests");
  if (!data) return <Loading problem={problem} retry={load} />;
  const decide = (leave: LeaveRequest, status: "approved" | "declined") => async (token: string) => {
    await api("PATCH", `/staff/${leave.staffId}/leave-requests/${leave.id}`, { token, body: { status } });
    await load();
  };
  return (
    <Panel title="Leave">
      {role !== "admin" && (
        <FormButton
          label="Ask for leave"
          save="Send request"
          onSave={async ({ from, to }, token) => {
            if (to! < from!) throw new Error("The last day must be on or after the first day.");
            await api("POST", "/leave-requests", { token, body: { from, to } });
            await load();
          }}
        >
          <label>
            First day
            <input name="from" type="date" min={clinicDate()} defaultValue={dayFrom(7)} required />
          </label>
          <label>
            Last day
            <input name="to" type="date" min={clinicDate()} defaultValue={dayFrom(7)} required />
          </label>
        </FormButton>
      )}
      {data.length === 0 && <p className="gap">No requests yet.</p>}
      <ul className="rows">
        {data.map((leave) => (
          <li key={leave.id}>
            <div className="what">
              <b>{leave.staffName}</b>
              <span>
                {shortDate(leave.from)}
                {leave.to !== leave.from && ` to ${shortDate(leave.to)}`}
              </span>
            </div>
            <span
              className={`tag ${leave.status === "pending" ? "warn" : leave.status === "approved" ? "completed" : ""}`}
            >
              {words(leave.status)}
            </span>
            {role === "admin" && leave.status === "pending" && (
              <>
                <Act label="Approve" primary work={decide(leave, "approved")} />
                <Act label="Decline" work={decide(leave, "declined")} />
              </>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export const MyWork = () => (
  <>
    <Roster title="Your shifts" />
    <Leave />
  </>
);

function RoleRequests({ onChange }: { onChange: () => void }) {
  const { data, problem, load } = useData<RoleRequest[]>("/role-requests");
  if (!data) return <Loading problem={problem} retry={load} />;
  const decide = (id: string, status: "approved" | "declined" | "ended") => async (token: string) => {
    await api("PATCH", `/role-requests/${id}`, { token, body: { status } });
    await load();
    onChange();
  };
  return (
    <Panel
      title="Role requests"
      hint="Real accounts wait for the clinic's owner. The admin demo is open to everyone, so it can decide on the samples only."
    >
      {data.length === 0 && <p className="gap">No requests yet.</p>}
      <ul className="rows">
        {data.map((request) => (
          <li key={request.id}>
            <div className="what">
              <b>{request.name}</b>
              <span>Wants to work as: {JOBS[request.role].toLowerCase()}</span>
              {!request.canDecide && request.status === "pending" && <span>Only the owner can decide</span>}
            </div>
            <span
              className={`tag ${request.status === "pending" ? "warn" : request.status === "approved" ? "completed" : ""}`}
            >
              {words(request.status)}
            </span>
            {request.canDecide && request.status === "pending" && (
              <>
                <Act label="Approve" primary work={decide(request.id, "approved")} />
                <Act label="Decline" work={decide(request.id, "declined")} />
              </>
            )}
            {request.canDecide && request.status === "approved" && (
              <Act label="End role" work={decide(request.id, "ended")} />
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export function Team() {
  const { data, problem, load } = useData<StaffMember[]>("/staff");
  return (
    <>
      <RoleRequests onChange={() => void load()} />
      {data ? (
        <Panel title="Team">
          <FormButton
            label="Add a team member"
            save="Save"
            hint="This adds a record, not a login. Use made-up details only."
            onSave={async (body, token) => {
              await api("POST", "/staff", { token, body });
              await load();
            }}
          >
            <label>
              Name
              <input name="name" maxLength={80} required autoFocus />
            </label>
            <label>
              Email
              <input name="email" type="email" maxLength={254} defaultValue="new@example.com" required />
            </label>
            <label>
              Role
              <select name="role">
                {Object.entries(JOBS).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          </FormButton>
          <ul className="rows">
            {data.map((person) => (
              <li key={person.id}>
                <div className="what">
                  <b>{person.name}</b>
                  <span>{person.email}</span>
                </div>
                <span className="tag">{JOBS[person.role]}</span>
              </li>
            ))}
          </ul>
        </Panel>
      ) : (
        <Loading problem={problem} retry={load} />
      )}
      <Leave />
      <Roster title="Shifts" />
    </>
  );
}

const STAGES: Application["stage"][] = ["applied", "shortlisted", "interview", "offer", "hired", "rejected"];

function Applications({ job }: { job: Job }) {
  const { data, problem, load } = useData<Application[]>(`/jobs/${job.id}/applications`);
  const action = useAction();
  if (!data) return <Loading problem={problem} retry={load} />;
  return (
    <Panel title={job.title} hint={job.description}>
      {data.length === 0 && <p className="gap">No applications yet.</p>}
      <ul className="rows">
        {data.map((person) => (
          <li key={person.id}>
            <div className="what">
              <b>{person.name}</b>
              <span>{person.summary}</span>
              <span>
                {person.email}, {person.phone}
              </span>
            </div>
            <label>
              Stage
              <select
                value={person.stage}
                disabled={action.busy}
                onChange={(event) => {
                  const stage = event.target.value;
                  action.run(async (token) => {
                    await api("PATCH", `/jobs/${job.id}/applications/${person.id}`, {
                      token,
                      body: { stage },
                    });
                    await load();
                  });
                }}
              >
                {STAGES.map((stage) => (
                  <option key={stage} value={stage}>
                    {words(stage)}
                  </option>
                ))}
              </select>
            </label>
          </li>
        ))}
      </ul>
      <Problem text={action.problem} />
    </Panel>
  );
}

export function Hiring() {
  const { data, problem, load } = useData<Job[]>("/jobs");
  if (!data) return <Loading problem={problem} retry={load} />;
  return (
    <>
      <Panel title="Open positions" hint="The clinic's own positions are on the public Careers page.">
        <FormButton
          label="Add a position"
          save="Add"
          hint="In this demo it shows only on this page, until the nightly reset."
          onSave={async (body, token) => {
            await api("POST", "/jobs", { token, body });
            await load();
          }}
        >
          <label>
            Title
            <input name="title" maxLength={200} required autoFocus />
          </label>
          <label className="full">
            Description
            <textarea name="description" maxLength={4000} defaultValue="Sample listing." required />
          </label>
        </FormButton>
      </Panel>
      {data.map((job) => (
        <Applications key={job.id} job={job} />
      ))}
    </>
  );
}

export function Audit() {
  const [day, setDay] = useState(clinicDate());
  const { data, problem, load } = useData<AuditEntry[]>(`/audit?date=${day}`);
  return (
    <>
      <Panel title="Audit log" hint="Every change is recorded, and so is every opening of a clinical record.">
        <div className="tools">
          <label>
            Day
            <input
              type="date"
              value={day}
              min={dayFrom(-89)}
              max={clinicDate()}
              onChange={(event) => event.target.value && setDay(event.target.value)}
            />
          </label>
        </div>
        {data?.length === 0 && (
          <p className="gap">Nothing recorded. The log starts again after each nightly reset.</p>
        )}
        <ul className="rows tight">
          {data?.map((entry) => (
            <li key={entry.id}>
              <div className="what">
                <b>{words(entry.action)}</b>
                <span>{entry.actorName}</span>
              </div>
              <span>{time(entry.at)}</span>
            </li>
          ))}
        </ul>
      </Panel>
      {!data && <Loading problem={problem} retry={load} />}
    </>
  );
}
