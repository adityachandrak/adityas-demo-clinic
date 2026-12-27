import { useState } from "react";
import { encode } from "uqr";
import { api, type Authenticator, type AuthenticatorSetup, type MyRole } from "../api";
import { JOBS } from "../format";
import { Act, FormButton, Loading, Panel, Problem, useAction, useClinic, useData } from "./ui";

/** The key as a QR code. It is drawn here in the page, because the key must not reach any other service. */
function QrCode({ text }: { text: string }) {
  const { size, data } = encode(text, { border: 3 });
  const dark = data.flatMap((line, y) => line.flatMap((on, x) => (on ? [`M${x} ${y}h1v1h-1z`] : [])));
  return (
    <svg
      className="qr"
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-label="QR code for your authenticator app"
    >
      <rect width={size} height={size} fill="#fff" />
      <path d={dark.join("")} fill="#000" shapeRendering="crispEdges" />
    </svg>
  );
}

const CodeField = () => (
  <label>
    Code from the app
    <input
      name="code"
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern="[0-9]{6}"
      title="6 digits"
      maxLength={6}
      required
    />
  </label>
);

const PasswordField = () => (
  <label>
    Password
    <input
      name="password"
      type="password"
      autoComplete="current-password"
      maxLength={99}
      required
      autoFocus
    />
  </label>
);

function Setup({
  setup,
  onDone,
  onStop,
}: {
  setup: AuthenticatorSetup;
  onDone: () => void;
  onStop: () => void;
}) {
  const { busy, problem, run } = useAction();
  const name = "Aditya Demo Clinic";
  const link = `otpauth://totp/${encodeURIComponent(name)}:my-account?secret=${setup.secret}&issuer=${encodeURIComponent(name)}`;
  return (
    <form
      className="inline"
      aria-label="Set up the authenticator app"
      onSubmit={(event) => {
        event.preventDefault();
        const code = String(new FormData(event.currentTarget).get("code"));
        void run(async (token) => {
          await api("PUT", "/me/authenticator", { token, body: { ticket: setup.ticket, code } });
          onDone();
        });
      }}
    >
      <h3>Scan this with your authenticator app</h3>
      <p className="hint">
        For example Google Authenticator, Microsoft Authenticator or Aegis. Do not share a picture of it:
        whoever has this code can make your sign-in codes.
      </p>
      <QrCode text={link} />
      <p>
        On this phone already? <a href={link}>Open the app</a>, or type this key by hand:
      </p>
      <p>
        <code className="key">{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
      </p>
      <div className="fields">
        <CodeField />
      </div>
      <div className="row">
        <button className="btn main small" disabled={busy}>
          {busy ? "Checking…" : "Turn on"}
        </button>
        <button type="button" className="btn glass small" disabled={busy} onClick={onStop}>
          Close
        </button>
      </div>
      <Problem text={problem} />
    </form>
  );
}

function SecondFactor() {
  const { data, problem, load } = useData<Authenticator>("/me/authenticator");
  const [setup, setSetup] = useState<AuthenticatorSetup | null>(null);
  if (!data) return <Loading problem={problem} retry={load} />;
  return (
    <Panel
      title="Authenticator app"
      hint="A second lock: signing in then needs your password and a code that changes every 30 seconds."
    >
      <p role="status">
        <span className="tag">{data.active ? "On" : "Off"}</span>
      </p>
      {setup ? (
        <Setup
          setup={setup}
          onStop={() => setSetup(null)}
          onDone={() => {
            setSetup(null);
            void load();
          }}
        />
      ) : data.active ? (
        <FormButton
          label="Turn it off"
          save="Turn off"
          plain
          onSave={async ({ password, code }, token) => {
            await api("POST", "/me/authenticator/removal", { token, body: { password, code } });
            await load();
          }}
        >
          <PasswordField />
          <CodeField />
        </FormButton>
      ) : (
        <FormButton
          label="Set it up"
          save="Show the QR code"
          onSave={async ({ password }, token) =>
            setSetup(
              await api<AuthenticatorSetup>("POST", "/me/authenticator", { token, body: { password } }),
            )
          }
        >
          <PasswordField />
        </FormButton>
      )}
    </Panel>
  );
}

const NEWS = {
  pending: "Waiting for the clinic's owner. Until they say yes, you stay a patient.",
  approved: "Approved. This lasts until tonight's reset.",
  declined: "The owner said no. You are still a patient.",
  ended: "This role has ended. You are a patient again.",
};

function Work({ onRole }: { onRole: () => void }) {
  const { role } = useClinic();
  const { data, problem, load } = useData<MyRole>("/me/role-request");
  if (!data) return <Loading problem={problem} retry={load} />;
  if (role === "admin")
    return (
      <Panel title="Work at the clinic">
        <p>You are the owner. Requests from visitors wait for you under Team.</p>
      </Panel>
    );
  const { request } = data;
  const open = request?.status === "pending" || request?.status === "approved";
  return (
    <Panel
      title="Work at the clinic"
      hint="Ask to try the front desk's, a doctor's or the accountant's screens. Only the owner can say yes, and you need the authenticator app. Nobody can ask to be an admin."
    >
      {request && (
        <p role="status">
          <b>{JOBS[request.role]}:</b> {NEWS[request.status]}
        </p>
      )}
      {open ? (
        <Act
          label={request.status === "pending" ? "Take back my request" : "Give up this role"}
          work={async (token) => {
            await api("POST", "/me/role-request/withdrawal", { token });
            await load();
            onRole();
          }}
        />
      ) : (
        <FormButton
          label="Ask for a role"
          save="Send request"
          onSave={async (body, token) => {
            await api("POST", "/me/role-request", { token, body });
            await load();
          }}
        >
          <label>
            Role
            <select name="role">
              {(["staff", "doctor", "accountant"] as const).map((id) => (
                <option key={id} value={id}>
                  {JOBS[id]}
                </option>
              ))}
            </select>
          </label>
        </FormButton>
      )}
    </Panel>
  );
}

/** Settings of an account the visitor made. The shared demo logins never see this. */
export function MyAccount({ onDeleted, onRole }: { onDeleted: () => void; onRole: () => void }) {
  const { me } = useClinic();
  return (
    <>
      <SecondFactor />
      <Work onRole={onRole} />
      <Panel title="Password">
        <p>To change it, sign out, press Sign in and then Forgot password. We email you a code.</p>
      </Panel>
      <Panel
        title="Delete my account"
        hint="Your login, visits, bills, messages and record go at once and for good. A sample file you uploaded goes within two days."
      >
        <FormButton
          label="Delete my account"
          save="Delete everything"
          hint={`This cannot be undone, ${me.name}. Type your password to confirm.`}
          plain
          onSave={async ({ password }, token) => {
            await api("POST", "/me/deletion", { token, body: { password } });
            onDeleted();
          }}
        >
          <PasswordField />
        </FormButton>
      </Panel>
    </>
  );
}
