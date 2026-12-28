import { useState } from "react";
import { api, type MedicineOrder, type PurchaseOrder, type StockItem, type TreatmentSupplies } from "../api";
import { dayFrom, rupees, shortDate, words } from "../format";
import { Act, FormButton, Loading, Panel, useClinic, useData, useFresh } from "./ui";

/** Visits, payments and other people change the stock too, so it looks again by itself. */
const SECONDS = 30;

/** Medicine the clinic gives out itself: reserved with the prescription, sold when the bill is paid. */
function Medicines({ onChange }: { onChange: () => Promise<void> }) {
  const { data, problem, load } = useFresh<MedicineOrder[]>("/medicines", SECONDS);
  if (!data) return <Loading problem={problem} retry={load} />;
  const act = (order: MedicineOrder, what: "handover" | "cancellation") => async (token: string) => {
    try {
      await api("POST", `/medicines/${order.id}/${what}`, { token });
    } finally {
      await Promise.all([load(), onChange()]);
    }
  };
  const list = (orders: MedicineOrder[]) => (
    <ul className="rows">
      {orders.map((order) => (
        <li key={order.id}>
          <div className="what">
            <b>{order.patientName}</b>
            <span>
              {order.lines.map((line) => `${line.quantity} × ${line.name}`).join(", ")},{" "}
              {rupees(order.totalPaise)}, {shortDate(order.createdAt)}
            </span>
          </div>
          <span className={`tag ${order.status === "sold" ? "completed" : "warn"}`}>
            {order.status === "sold" ? "Paid" : "Not paid"}
          </span>
          {!order.takenAt && <Act label="Handed over" primary work={act(order, "handover")} />}
          {!order.takenAt && order.status === "reserved" && (
            <Act label="Not wanted" work={act(order, "cancellation")} />
          )}
        </li>
      ))}
    </ul>
  );
  const waiting = data.filter((order) => !order.takenAt);
  const unpaid = data.filter((order) => order.takenAt);
  return (
    <>
      <Panel
        title="Medicine to hand over"
        hint="Reserved by a dentist's prescription and already on the bill. Not collected and not paid within 24 hours, it goes back on the shelf by itself."
      >
        {waiting.length ? list(waiting) : <p>Nothing is waiting.</p>}
      </Panel>
      <Panel
        title="Unpaid medicine"
        hint="The patient has it, but the bill is open. It leaves this list when the bill is paid."
      >
        {unpaid.length ? list(unpaid) : <p>Everything is paid.</p>}
      </Panel>
    </>
  );
}

export function Stock() {
  const { role } = useClinic();
  const [filter, setFilter] = useState("");
  const { data, problem, load } = useFresh<StockItem[]>("/stock", SECONDS);
  const canChange = role === "staff" || role === "admin";
  const orders = useFresh<PurchaseOrder[]>(role === "doctor" ? "" : "/purchase-orders", SECONDS);
  const treatments = useData<TreatmentSupplies[]>("/treatment-supplies");
  if (!data) return <Loading problem={problem} retry={load} />;
  const low = (item: StockItem) => item.quantity - item.reserved <= item.reorderLevel;
  const expiring = (item: StockItem) => Boolean(item.nextExpiry && item.nextExpiry <= dayFrom(30));
  const shown = data.filter((item) =>
    filter === "low" ? low(item) : filter === "expiring" ? expiring(item) : true,
  );
  const name = (id: string) => data.find((item) => item.id === id)?.name ?? "Item";
  return (
    <>
      {canChange && <Medicines onChange={load} />}
      <Panel title="Medicine and stock">
        <div className="chips gap" role="group" aria-label="Filter stock">
          {[
            ["", `All (${data.length})`],
            ["low", `Running low (${data.filter(low).length})`],
            ["expiring", `Expiring in 30 days (${data.filter(expiring).length})`],
          ].map(([id, label]) => (
            <button
              key={id}
              className="btn glass"
              aria-pressed={filter === id}
              onClick={() => setFilter(id!)}
            >
              {label}
            </button>
          ))}
        </div>
        {shown.length === 0 && <p>Nothing here. All good.</p>}
        <ul className="rows">
          {shown.map((item) => (
            <li key={item.id}>
              <div className="what">
                <b>{item.name}</b>
                <span>
                  {item.quantity - item.reserved} {item.unit}
                  {item.reserved > 0 && ` free, ${item.reserved} reserved`}, reorder at {item.reorderLevel}
                  {item.nextExpiry && `, next expiry ${shortDate(item.nextExpiry)}`}
                </span>
              </div>
              {low(item) && <span className="tag warn">Low</span>}
              {expiring(item) && <span className="tag warn">Expiring</span>}
              {canChange && (
                <FormButton
                  label="Change"
                  plain
                  save="Save"
                  hint="Used stock leaves the batch that expires first. A batch and expiry are needed only when receiving."
                  onSave={async ({ kind, quantity, batch, expiry }, token) => {
                    const body = {
                      kind,
                      quantity: Number(quantity),
                      ...(kind === "receive" && { batch, expiry: expiry || undefined }),
                    };
                    await api("POST", `/stock/${item.id}/movements`, { token, body });
                    await load();
                  }}
                >
                  <label>
                    What happened
                    <select name="kind">
                      <option value="use">Used</option>
                      <option value="receive">Received</option>
                      <option value="write_off">Thrown away</option>
                    </select>
                  </label>
                  <label>
                    Quantity
                    <input name="quantity" type="number" min={1} max={100000} required autoFocus />
                  </label>
                  <label>
                    Batch
                    <input name="batch" pattern="[A-Za-z0-9\-]{1,40}" title="Letters, digits and hyphens" />
                  </label>
                  <label>
                    Expiry
                    <input name="expiry" type="date" min={dayFrom(1)} />
                  </label>
                </FormButton>
              )}
            </li>
          ))}
        </ul>
      </Panel>
      {orders.data && (
        <Panel
          title="Purchase orders"
          hint="Drafted by hand, or by itself when stock runs low. Admin approves, and the front desk marks what arrives."
        >
          {canChange && (
            <FormButton
              label="Draft an order"
              save="Save draft"
              onSave={async ({ supplier, itemId, quantity }, token) => {
                const body = { supplier, lines: [{ itemId, quantity: Number(quantity) }] };
                await api("POST", "/purchase-orders", { token, body });
                await orders.load();
              }}
            >
              <label>
                Supplier
                <input name="supplier" maxLength={200} defaultValue="Sample Dental Supplies" required />
              </label>
              <label>
                Item
                <select name="itemId">
                  {data.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Quantity
                <input name="quantity" type="number" min={1} max={100000} defaultValue={50} required />
              </label>
            </FormButton>
          )}
          <ul className="rows">
            {orders.data.map((order) => (
              <li key={order.id}>
                <div className="what">
                  <b>{order.lines.map((line) => `${line.quantity} × ${name(line.itemId)}`).join(", ")}</b>
                  <span>{order.supplier}</span>
                </div>
                <span className={`tag ${order.status === "draft" ? "warn" : "completed"}`}>
                  {words(order.status)}
                </span>
                {order.status === "draft" && role === "admin" && (
                  <Act
                    label="Approve"
                    primary
                    work={async (token) => {
                      await api("POST", `/purchase-orders/${order.id}/approval`, { token });
                      await orders.load();
                    }}
                  />
                )}
                {order.status === "approved" && canChange && (
                  <FormButton
                    label="Received"
                    plain
                    save="Add to stock"
                    hint="Everything on this order goes on the shelf. Batch and expiry are on the box."
                    onSave={async ({ batch, expiry }, token) => {
                      await api("POST", `/purchase-orders/${order.id}/receipt`, {
                        token,
                        body: { batch, expiry },
                      });
                      await Promise.all([orders.load(), load()]);
                    }}
                  >
                    <label>
                      Batch
                      <input
                        name="batch"
                        pattern="[A-Za-z0-9\-]{1,40}"
                        title="Letters, digits and hyphens"
                        defaultValue={`PO-${order.id.slice(-6)}`}
                        required
                      />
                    </label>
                    <label>
                      Expiry
                      <input
                        name="expiry"
                        type="date"
                        min={dayFrom(1)}
                        defaultValue={dayFrom(365)}
                        required
                      />
                    </label>
                  </FormButton>
                )}
              </li>
            ))}
          </ul>
        </Panel>
      )}
      {treatments.data && (
        <Panel
          title="What each treatment uses"
          hint="Leaves the stock by itself when a visit is completed. A made-up list for this demo."
        >
          <ul className="rows tight">
            {treatments.data.map((treatment) => (
              <li key={treatment.serviceId}>
                <div className="what">
                  <b>{treatment.serviceName}</b>
                  <span>
                    {treatment.supplies.map((line) => `${line.quantity} × ${name(line.itemId)}`).join(", ") ||
                      "Nothing"}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}
