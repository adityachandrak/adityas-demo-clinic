import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, type Invoice, type OnlinePayment } from "../api";
import { rupees, shortDate, time } from "../format";
import { Loading, Panel, Problem, useAction, useData } from "./ui";

// Made up, and never typed in: this page has no field for a real card, UPI ID or bank.
const WAYS = [
  ["upi", "UPI", "demo-patient@example"],
  ["card", "Card", "Demo card ending in 0000"],
  ["netbanking", "Netbanking", "Demo Bank, savings account"],
] as const;
type Way = (typeof WAYS)[number][0];

/** The simulated payment of one bill: choose a way, approve it with a code, done. */
export function Pay({ id }: { id: string }) {
  const { data, problem: missing, load } = useData<Invoice[]>("/invoices");
  const { busy, problem, run } = useAction();
  const [way, setWay] = useState<Way>("upi");
  const [payment, setPayment] = useState<OnlinePayment | null>(null);
  const bill = data?.find((item) => item.id === id);
  const paid = bill?.status === "paid";
  const step = paid ? "done" : payment ? payment.status : "choose";
  // A new step replaces the old one, so people who use a screen reader are told.
  const top = useRef<HTMLDivElement>(null);
  const shown = useRef(step);
  useEffect(() => {
    if (shown.current !== step) top.current?.focus();
    shown.current = step;
  }, [step]);

  if (!data) return <Loading problem={missing} retry={load} />;
  if (!bill)
    return (
      <Panel title="This bill is not here" hint="The demo starts fresh every night.">
        <Back />
      </Panel>
    );
  const amount = rupees(bill.totalPaise);

  const start = () =>
    run(async (token) => {
      try {
        setPayment(await api<OnlinePayment>("POST", `/invoices/${id}/online-payments`, { token }));
      } finally {
        await load(); // Perhaps the front desk marked it as paid meanwhile.
      }
    });

  return (
    <div ref={top} tabIndex={-1} className="pay">
      {paid ? (
        <Panel title="Payment received">
          <p className="good">
            {amount} paid{bill.paidAt && `, ${shortDate(bill.paidAt)}, ${time(bill.paidAt)}`}.
            {bill.reference && ` Reference ${bill.reference}.`}
          </p>
          <p>
            The receipt is under Bills. Your messages, the front desk and the clinic's income update by
            themselves.
          </p>
          <Back />
        </Panel>
      ) : payment?.status === "failed" ? (
        <Panel title="The payment failed" hint="Nothing was paid and the bill is still open.">
          <div className="row">
            <button className="btn main small" onClick={() => setPayment(null)}>
              Try again
            </button>
          </div>
          <Back />
        </Panel>
      ) : payment ? (
        <Approve payment={payment} bill={bill} way={way} onChange={setPayment} reload={load} />
      ) : (
        <Panel
          title={`Pay ${amount}`}
          hint={`${bill.lines.map((line) => line.description).join(", ")}, ${shortDate(bill.createdAt)}`}
        >
          <p className="demo">
            <b>This is a simulation.</b> No payment company is involved and no money moves. Never type a real
            card number, UPI ID or bank password into a demo.
          </p>
          <fieldset className="ways">
            <legend>How would you like to pay?</legend>
            {WAYS.map(([key, name, example]) => (
              <label key={key}>
                <input type="radio" name="way" checked={way === key} onChange={() => setWay(key)} />
                <span>
                  <b>{name}</b>
                  {example}
                </span>
              </label>
            ))}
          </fieldset>
          <div className="row">
            <button className="btn main" disabled={busy} onClick={() => void start()}>
              {busy ? "Starting…" : `Pay ${amount}`}
            </button>
          </div>
          <Problem text={problem} />
          <Back />
        </Panel>
      )}
    </div>
  );
}

/** What the bank's own page would show. */
function Approve({
  payment,
  bill,
  way,
  onChange,
  reload,
}: {
  payment: OnlinePayment;
  bill: Invoice;
  way: Way;
  onChange: (payment: OnlinePayment | null) => void;
  reload: () => Promise<void>;
}) {
  const { busy, problem, run } = useAction();
  const amount = rupees(payment.amountPaise);
  const decide = (approve: boolean, code?: string) =>
    run(async (token) => {
      const path = `/invoices/${bill.id}/online-payments/${payment.id}/decision`;
      try {
        onChange(await api<OnlinePayment>("POST", path, { token, body: { approve, method: way, code } }));
      } finally {
        await reload(); // Perhaps the front desk marked it as paid meanwhile.
      }
    });
  function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void decide(true, String(new FormData(event.currentTarget).get("code")));
  }
  return (
    <Panel title={`Approve ${amount}`} hint={`Demo step: ${WAYS.find(([key]) => key === way)![2]}.`}>
      <p>
        A real bank would send a code to your phone. This demo shows it here: <b>{payment.demoCode}</b>
      </p>
      <form className="inline" onSubmit={approve}>
        <div className="fields">
          <label>
            Demo code
            <input
              name="code"
              inputMode="numeric"
              autoComplete="off"
              pattern="[0-9]{6}"
              title="6 digits"
              maxLength={6}
              required
            />
          </label>
        </div>
        <div className="row">
          <button className="btn main small" disabled={busy}>
            {busy ? "Checking…" : `Approve ${amount}`}
          </button>
          <button
            type="button"
            className="btn glass small"
            disabled={busy}
            onClick={() => void decide(false)}
          >
            Decline
          </button>
        </div>
      </form>
      <p className="hint">Valid until {time(payment.expiresAt)}. Three wrong codes end this payment.</p>
      <Problem text={problem} />
      {problem && (
        <div className="row">
          <button className="btn glass small" onClick={() => onChange(null)}>
            Start a new payment
          </button>
        </div>
      )}
    </Panel>
  );
}

const Back = () => (
  <div className="row">
    <a className="btn glass small" href="#bills">
      Back to Bills
    </a>
  </div>
);
