import { useState } from "react";
import { api, type PurchaseOrder, type StockItem } from "../api";
import { dayFrom, shortDate, words } from "../format";
import { Act, FormButton, Loading, Panel, useClinic, useData } from "./ui";

export function Stock() {
  const { role } = useClinic();
  const [filter, setFilter] = useState("");
  const { data, problem, load } = useData<StockItem[]>("/stock");
  const canChange = role === "staff" || role === "admin";
  const orders = useData<PurchaseOrder[]>(role === "doctor" ? "" : "/purchase-orders");
  if (!data) return <Loading problem={problem} retry={load} />;
  const low = (item: StockItem) => item.quantity <= item.reorderLevel;
  const expiring = (item: StockItem) => Boolean(item.nextExpiry && item.nextExpiry <= dayFrom(30));
  const shown = data.filter((item) =>
    filter === "low" ? low(item) : filter === "expiring" ? expiring(item) : true,
  );
  const name = (id: string) => data.find((item) => item.id === id)?.name ?? "Item";
  return (
    <>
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
                  {item.quantity} {item.unit}, reorder at {item.reorderLevel}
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
        <Panel title="Purchase orders" hint="The front desk drafts an order, and Admin approves it.">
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
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}
