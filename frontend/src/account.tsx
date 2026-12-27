import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, type Session, signInOwn } from "./api";
import { message } from "./format";

export type Step = "create" | "code" | "enter";

const TITLES: Record<Step, string> = {
  create: "Create your account",
  code: "Check your email",
  enter: "Sign in",
};

type Props = { first: Step; onEnter: (value: Session) => void; onBack: () => void };

/** Sign up, prove the address with the emailed code, and sign in. */
export function Account({ first, onEnter, onBack }: Props) {
  const [step, setStep] = useState(first);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [shown, setShown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [news, setNews] = useState("");
  const title = useRef<HTMLHeadingElement>(null);
  // A new step replaces the form, so the keyboard and the screen reader start at its title.
  useEffect(() => title.current?.focus(), [step]);

  function go(next: Step, text = "") {
    setStep(next);
    setProblem("");
    setNews(text);
    setCode("");
  }

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    setNews("");
    try {
      await work();
    } catch (error) {
      setProblem(message(error));
    } finally {
      setBusy(false);
    }
  }

  async function enter() {
    try {
      onEnter(await signInOwn(email.trim(), password));
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 409)) throw error;
      go("code", "This address is not confirmed yet. Type the code we emailed, or ask for a new one.");
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      if (step === "enter") return enter();
      if (step === "create") {
        await api("POST", "/accounts", { body: { name: name.trim(), email: email.trim(), password } });
        return go("code");
      }
      await api("POST", "/accounts/confirmation", { body: { email: email.trim(), code: code.trim() } });
      try {
        await enter();
      } catch (error) {
        go("enter", "Your address is confirmed. Please sign in.");
        throw error;
      }
    });
  }

  const again = () =>
    run(async () => {
      await api("POST", "/accounts/codes", { body: { email: email.trim() } });
      setNews("A new code is on its way. Only the newest one works.");
    });

  return (
    <div className="panel glass solid account">
      <h1 ref={title} tabIndex={-1}>
        {TITLES[step]}
      </h1>
      {step === "create" && (
        <p className="hint">
          For a look around only: your visits are cleared every night and the account is deleted within two
          days. Other visitors never see your name or email. Please use a password you use nowhere else.
        </p>
      )}
      {step === "code" && (
        <p className="hint">
          If {email.trim()} is new here, a 6-digit code is on its way. Look in spam too. If you already have
          an account, sign in instead.
        </p>
      )}
      <form onSubmit={submit}>
        {step === "create" && (
          <label>
            Name
            <input
              autoComplete="name"
              maxLength={80}
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
        )}
        {step !== "code" && (
          <>
            <label>
              Email
              <input
                type="email"
                autoComplete="username"
                maxLength={254}
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </label>
            <label>
              Password
              <input
                type={shown ? "text" : "password"}
                autoComplete={step === "create" ? "new-password" : "current-password"}
                minLength={step === "create" ? 12 : undefined}
                maxLength={99}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-describedby={step === "create" ? "password-rule" : undefined}
              />
            </label>
            {step === "create" && (
              <p className="hint" id="password-rule">
                At least 12 characters, with a capital letter, a small letter and a number.
              </p>
            )}
            <label className="check">
              <input type="checkbox" checked={shown} onChange={(event) => setShown(event.target.checked)} />
              Show password
            </label>
          </>
        )}
        {step === "code" && (
          <label>
            Code from the email
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              title="6 digits"
              maxLength={6}
              required
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
          </label>
        )}
        <button className="btn main" disabled={busy}>
          {busy ? "One moment…" : { create: "Email me a code", code: "Confirm", enter: "Sign in" }[step]}
        </button>
        <p role="alert" className="bad">
          {problem}
        </p>
        <p role="status" className="good">
          {news}
        </p>
      </form>
      <div className="row">
        {step === "code" && (
          <button className="btn glass small" disabled={busy} onClick={again}>
            Send a new code
          </button>
        )}
        {step === "create" && (
          <button className="btn glass small" onClick={() => go("enter")}>
            I have an account
          </button>
        )}
        {step === "code" && (
          <button className="btn glass small" onClick={() => go("enter")}>
            Sign in instead
          </button>
        )}
        {step === "enter" && (
          <button className="btn glass small" onClick={() => go("create")}>
            Create account
          </button>
        )}
        <button className="btn glass small" onClick={onBack}>
          Back to demo logins
        </button>
      </div>
    </div>
  );
}
