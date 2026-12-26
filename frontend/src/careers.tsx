import { type FormEvent, useEffect, useState } from "react";
import { api, type Job } from "./api";
import { message } from "./format";
import { mount } from "./layout";

function Apply({ job }: { job: Job }) {
  const [state, setState] = useState<"closed" | "open" | "busy" | "sent">("closed");
  const [problem, setProblem] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    body.phone = `+91${body.phone!.replace(/\D/g, "").slice(-10)}`;
    setState("busy");
    setProblem("");
    try {
      await api("POST", `/jobs/${job.id}/applications`, { body });
      setState("sent");
    } catch (error) {
      setProblem(message(error));
      setState("open");
    }
  }
  if (state === "sent") return <p className="good">Demo application received.</p>;
  if (state === "closed") {
    return (
      <div className="row">
        <button className="btn main" onClick={() => setState("open")}>
          Try applying<span className="off-screen"> for {job.title}</span>
        </button>
      </div>
    );
  }
  return (
    <form className="apply" onSubmit={submit}>
      <p className="hint">
        Made-up details are fine. Your name and note are visible in the open demo admin view until the nightly
        reset; email and phone are masked before saving.
      </p>
      <label>
        Name
        <input name="name" maxLength={80} required autoFocus />
      </label>
      <label>
        Email
        <input name="email" type="email" maxLength={254} required />
      </label>
      <label>
        Mobile number in India
        <input
          name="phone"
          type="tel"
          pattern="(\+?91[ \-]?)?[6-9]\d{4}[ \-]?\d{5}"
          title="10 digits"
          required
        />
      </label>
      <label>
        Short note
        <textarea name="summary" maxLength={2000} required />
      </label>
      <button className="btn main" disabled={state === "busy"}>
        {state === "busy" ? "Sending…" : "Send demo application"}
      </button>
      <p role="alert" className="bad">
        {problem}
      </p>
    </form>
  );
}

function Careers() {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    api<Job[]>("GET", "/jobs")
      .then(setJobs)
      .catch((error) => setProblem(message(error)));
  }, []);
  return (
    <section className="band page">
      <div className="in">
        <div className="head glass">
          <h1>Careers</h1>
          <p>Sample openings. These are not real jobs.</p>
        </div>
        <div role="status">
          {problem && <p className="panel glass solid bad">{problem}</p>}
          {!jobs && !problem && <p className="panel glass solid">Loading openings…</p>}
          {jobs?.length === 0 && <p className="panel glass solid">No openings right now.</p>}
        </div>
        {jobs?.map((job) => (
          <article className="panel glass solid" key={job.id}>
            <h2>{job.title}</h2>
            <p>{job.description}</p>
            <Apply job={job} />
          </article>
        ))}
      </div>
    </section>
  );
}

mount(<Careers />, 0.25);
