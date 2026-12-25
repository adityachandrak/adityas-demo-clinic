import { useState } from "react";
import { api, type Expense, type FinanceReport, type Invoice, type Patient } from "../api";
import { clinicDate, dayFrom, lastMonths, monthName, rupees, shortDate } from "../format";
import { Act, FormButton, Loading, Panel, PrintButton, useClinic, useData, useServices } from "./ui";

const MONTHS = lastMonths(3);

function MonthPicker({ month, onMonth }: { month: string; onMonth: (month: string) => void }) {
  return (
    <div className="tools">
      <label>
        Month
        <select value={month} onChange={(event) => onMonth(event.target.value)}>
          {[...MONTHS].reverse().map((value) => (
            <option key={value} value={value}>
              {monthName(value)}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

const PAY: { [status in Invoice["status"]]: string } = { draft: "To pay", issued: "To pay", paid: "Paid" };

export function Bills() {
  const { role } = useClinic();
  const own = role === "patient";
  const [month, setMonth] = useState(MONTHS.at(-1)!);
  const [unpaid, setUnpaid] = useState(false);
  const { data, problem, load } = useData<Invoice[]>(own ? "/invoices" : `/invoices?month=${month}`);
  // Accountants may not list patients, so they only collect on existing bills.
  const canCreate = role === "staff" || role === "admin";
  const { data: patients } = useData<Patient[]>(canCreate ? "/patients" : "");
  const services = useServices();
  const bills = data?.filter((bill) => !unpaid || bill.status !== "paid");
  return (
    <>
      <Panel title={own ? "Your bills" : "Bills"}>
        {!own && <MonthPicker month={month} onMonth={setMonth} />}
        {!own && (
          <label className="check">
            <input type="checkbox" checked={unpaid} onChange={(event) => setUnpaid(event.target.checked)} />
            Only unpaid
          </label>
        )}
        {canCreate && patients && (
          <FormButton
            label="Create a bill"
            save="Save bill"
            onSave={async ({ patientId, serviceId, amount }, token) => {
              const description = services.find((service) => service.id === serviceId)!.name;
              const lines = [{ description, amountPaise: Math.round(Number(amount) * 100) }];
              await api("POST", "/invoices", { token, body: { patientId, lines } });
              setMonth(MONTHS.at(-1)!);
              await load();
            }}
          >
            <label>
              Patient
              <select name="patientId" required>
                {patients.map((patient) => (
                  <option key={patient.id} value={patient.id}>
                    {patient.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Treatment
              <select name="serviceId" required>
                {services.map((service) => (
                  <option key={service.id} value={service.id}>
                    {service.name}, from {rupees(service.startingPricePaise)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Amount in rupees
              <input name="amount" type="number" min={1} max={1000000} required />
            </label>
          </FormButton>
        )}
        {bills?.length === 0 && <p className="gap">No bills to show.</p>}
        <ul className="rows">
          {bills?.map((bill) => (
            <li key={bill.id} id={`bill-${bill.id}`}>
              <div className="what">
                <p className="paper">Aditya's Dental Clinic. Portfolio demo, not a real bill.</p>
                <b>
                  {own ? "" : `${bill.patientName}, `}
                  {rupees(bill.totalPaise)}
                </b>
                <span>
                  {bill.lines.map((line) => line.description).join(", ")}, {shortDate(bill.createdAt)}
                </span>
              </div>
              <span className={`tag ${bill.status === "paid" ? "completed" : "warn"}`}>
                {PAY[bill.status]}
              </span>
              {bill.status !== "paid" && (canCreate || role === "accountant") && (
                <Act
                  label="Mark paid"
                  primary
                  work={async (token) => {
                    await api("POST", `/invoices/${bill.id}/payments`, {
                      token,
                      body: { method: "upi_demo" },
                    });
                    await load();
                  }}
                />
              )}
              {own && <PrintButton target={`bill-${bill.id}`} />}
            </li>
          ))}
        </ul>
      </Panel>
      {!data && <Loading problem={problem} retry={load} />}
    </>
  );
}

export function Expenses() {
  const [month, setMonth] = useState(MONTHS.at(-1)!);
  const { data, problem, load } = useData<Expense[]>(`/expenses?month=${month}`);
  return (
    <>
      <Panel title="Expenses">
        <MonthPicker month={month} onMonth={setMonth} />
        <FormButton
          label="Add an expense"
          save="Save expense"
          onSave={async ({ date, category, amount }, token) => {
            const body = { date, category, amountPaise: Math.round(Number(amount) * 100) };
            await api("POST", "/expenses", { token, body });
            if (MONTHS.includes(date!.slice(0, 7))) setMonth(date!.slice(0, 7));
            await load();
          }}
        >
          <label>
            Date
            <input
              name="date"
              type="date"
              min={dayFrom(-60)}
              max={clinicDate()}
              defaultValue={clinicDate()}
              required
            />
          </label>
          <label>
            What for
            <input name="category" maxLength={60} required autoFocus />
          </label>
          <label>
            Amount in rupees
            <input name="amount" type="number" min={1} max={1000000} required />
          </label>
        </FormButton>
        {data?.length === 0 && <p className="gap">No expenses in this month.</p>}
        <ul className="rows">
          {data?.map((expense) => (
            <li key={expense.id}>
              <div className="what">
                <b>{expense.category}</b>
                <span>{shortDate(expense.date)}</span>
              </div>
              <b>{rupees(expense.amountPaise)}</b>
            </li>
          ))}
        </ul>
      </Panel>
      {!data && <Loading problem={problem} retry={load} />}
    </>
  );
}

/** Horizontal bars. Every value is written out, so colour is never the only clue. */
function Bars({ rows }: { rows: { label: string; value: number; kind: "income" | "expense" }[] }) {
  const most = Math.max(1, ...rows.map((row) => row.value));
  return (
    <ul className="bars">
      {rows.map((row) => (
        <li key={row.label + row.kind} title={`${row.label}: ${rupees(row.value)}`}>
          <span>{row.label}</span>
          <svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">
            <rect className={row.kind} width={(row.value / most) * 100} height="10" />
          </svg>
          <b>{rupees(row.value)}</b>
        </li>
      ))}
    </ul>
  );
}

export function Overview() {
  const now = MONTHS.at(-1)!;
  const reports = [
    useData<FinanceReport>(`/reports/finance?month=${MONTHS[0]}`),
    useData<FinanceReport>(`/reports/finance?month=${MONTHS[1]}`),
    useData<FinanceReport>(`/reports/finance?month=${now}`),
  ];
  const { data: bills } = useData<Invoice[]>(`/invoices?month=${now}`);
  const latest = reports[2]!;
  if (!latest.data) return <Loading problem={latest.problem} retry={latest.load} />;

  const treatments = new Map<string, number>();
  for (const bill of bills ?? []) {
    if (bill.status !== "paid") continue;
    for (const line of bill.lines) {
      treatments.set(line.description, (treatments.get(line.description) ?? 0) + line.amountPaise);
    }
  }
  const top = [...treatments].sort((a, b) => b[1] - a[1]).slice(0, 6);
  return (
    <>
      <Panel title={`${monthName(now)} so far`}>
        <dl className="facts">
          {(
            [
              ["Income", latest.data.revenuePaise],
              ["Still to collect", latest.data.outstandingPaise],
              ["Expenses", latest.data.expensesPaise],
              ["Profit", latest.data.profitPaise],
            ] as const
          ).map(([label, paise]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{rupees(paise)}</dd>
            </div>
          ))}
        </dl>
      </Panel>
      <div className="split">
        <section className="glass solid">
          <h3>Income and expenses by month</h3>
          <ul className="legend">
            <li>
              <i className="income" />
              Income
            </li>
            <li>
              <i className="expense" />
              Expenses
            </li>
          </ul>
          <Bars
            rows={reports.flatMap(({ data }) =>
              data
                ? [
                    { label: monthName(data.month), value: data.revenuePaise, kind: "income" as const },
                    { label: monthName(data.month), value: data.expensesPaise, kind: "expense" as const },
                  ]
                : [],
            )}
          />
        </section>
        <section className="glass solid">
          <h3>Top treatments by income this month</h3>
          {top.length ? (
            <Bars rows={top.map(([label, value]) => ({ label, value, kind: "income" }))} />
          ) : (
            <p className="gap">No paid bills yet this month.</p>
          )}
        </section>
      </div>
    </>
  );
}
