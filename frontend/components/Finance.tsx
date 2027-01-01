import { useEffect, useState, useRef } from "react";
import {
  amount,
  api,
  message,
  Balances,
  FinanceKind,
  FinanceInput,
  Ledger,
  Report,
  Refs,
} from "../lib/api";
import { Loading, ErrorBox } from "./common";

const labels: Record<keyof Balances, string> = {
  total: "Invoice total",
  paid: "Net payments",
  outstanding: "Outstanding",
  claimed: "Claimed",
  expected: "Expected",
  received: "Received",
  due: "Reimbursement due",
  out_of_pocket: "Out of pocket",
};
const operations: Record<FinanceKind, string> = {
  payment: "Record payment",
  claim: "Open claim",
  receipt: "Record receipt",
  reverse_payment: "Reverse payment",
  reverse: "Reverse receipt",
  void: "Void claim",
  reject: "Reject claim",
};
const keys = Object.keys(labels) as (keyof Balances)[];
const words = (s: string) => s.replaceAll("_", " ");
function Status({ value }: { value: string }) {
  const color = ["paid", "reimbursed"].includes(value)
    ? "approved"
    : value === "rejected"
    ? "rejected"
    : value === "none"
    ? "draft"
    : "under_review";
  return <span className={"badge capitalize " + color}>{words(value)}</span>;
}
export function Totals({
  balances,
  unit,
  fields = keys,
}: {
  balances: Balances;
  unit: string;
  fields?: (keyof Balances)[];
}) {
  return (
    <dl className="moneygrid">
      {fields.map((k) => (
        <div key={k}>
          <dt>{labels[k]}</dt>
          <dd>{amount(balances[k], unit)}</dd>
        </div>
      ))}
    </dl>
  );
}
export function InvoiceFinance({
  id,
  admin,
  refresh,
}: {
  id: number;
  admin: boolean;
  refresh: () => Promise<void>;
}) {
  const [data, setData] = useState<Ledger>(),
    [error, setError] = useState(""),
    [success, setSuccess] = useState("");
  const [pending, setPending] = useState<{
      kind: FinanceKind;
      target?: number;
    }>(),
    [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => {
    api
      .finances(id)
      .then(setData)
      .catch((e) => setError(message(e)));
  }, [id]);
  if (!data)
    return error ? (
      <ErrorBox error={error} />
    ) : (
      <Loading text="Loading simulated transactions…" />
    );
  const { summary: s, history } = data;
  const start = (kind: FinanceKind, target?: number) => {
    setPending({ kind, target });
    setSuccess("");
    setError("");
  };
  const correction =
    pending &&
    ["reverse", "reverse_payment", "reject", "void"].includes(pending.kind);
  async function save(form: FormData) {
    if (lock.current || !pending) return;
    const field = (name: string) => String(form.get(name) || "").trim();
    const body: FinanceInput = {
      ...pending,
      date: field("date"),
      currency: s.currency,
      reference: field("reference"),
      notes: field("notes"),
    };
    if (!correction) body.amount = field("amount");
    if (pending.kind === "claim") body.expected = field("expected");
    if (
      !window.confirm(
        operations[pending.kind] +
          " · " +
          (body.amount
            ? amount(body.amount, s.currency)
            : "entry #" + pending.target) +
          "? Simulation only."
      )
    )
      return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await api.record(id, body);
      setData(result);
      setSuccess("Simulated entry recorded.");
      setPending(undefined);
      await refresh();
    } catch (e) {
      setError(message(e));
      try {
        setData(await api.finances(id));
      } catch {
        /* retain input */
      }
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <section aria-label="Simulated finances" className="panel stack p-5">
      <div>
        <h2>Simulated finances</h2>
        <p>No money moves. No insurer is contacted.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Status value={s.payment_status} />
        <Status value={s.claim_status} />
      </div>
      <Totals balances={s} unit={s.currency} />
      {s.flags.length > 0 && (
        <p className="warning p-2 rounded">{s.flags.map(words).join(" · ")}</p>
      )}
      <ErrorBox error={error} />
      {success && (
        <div role="status" className="notice">
          {success}
        </div>
      )}
      {admin && !pending && (
        <div className="actions">
          {s.outstanding !== "0.00" && (
            <button className="primary" onClick={() => start("payment")}>
              Record payment
            </button>
          )}
          {s.paid !== "0.00" && !s.claim_id && (
            <button onClick={() => start("claim")}>Open claim</button>
          )}
          {s.claim_id !== null && s.due !== "0.00" && (
            <button
              className="primary"
              onClick={() => start("receipt", s.claim_id!)}
            >
              Record receipt
            </button>
          )}
          {s.claim_id !== null && s.received === "0.00" && (
            <>
              <button onClick={() => start("reject", s.claim_id!)}>
                Reject claim
              </button>
              <button onClick={() => start("void", s.claim_id!)}>
                Void claim
              </button>
            </>
          )}
        </div>
      )}
      {admin && pending && (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            void save(new FormData(event.currentTarget));
          }}
        >
          <h3>
            {operations[pending.kind]} · {s.currency}{" "}
            {pending.target && " · #" + pending.target}
          </h3>
          <fieldset disabled={busy} className="fieldgrid">
            <label>
              Reference
              <input name="reference" required maxLength={64} />
            </label>
            <label>
              Transaction date
              <input
                name="date"
                type="date"
                required
                max={new Date().toISOString().slice(0, 10)}
                defaultValue={new Date().toISOString().slice(0, 10)}
              />
            </label>
            {!correction && (
              <label>
                {pending.kind === "claim" ? "Claimed amount" : "Amount"}
                <input
                  name="amount"
                  inputMode="decimal"
                  required
                  placeholder="0.00"
                />
              </label>
            )}
            {pending.kind === "claim" && (
              <label>
                Expected amount
                <input name="expected" inputMode="decimal" required />
              </label>
            )}
            <label>
              {correction ? "Reason" : "Notes"}
              <input name="notes" maxLength={300} required={!!correction} />
            </label>
          </fieldset>
          <div className="actions">
            <button
              type="button"
              disabled={busy}
              onClick={() => setPending(undefined)}
            >
              Cancel
            </button>
            <button className="primary" disabled={busy}>
              {busy ? "Saving…" : "Confirm simulation"}
            </button>
          </div>
        </form>
      )}
      <h3>Transaction history</h3>
      {!history.length && <p>No simulated entries yet.</p>}
      {[...history].reverse().map((row) => (
        <div className="event" key={row.kind + row.id}>
          <b>
            #{row.id} {words(row.kind)} · {amount(row.amount, row.currency)}
          </b>
          {row.expected && " · expected " + row.expected}
          <p>
            {row.date} · {row.reference} · {row.actor} · {row.status}
            {row.reversal_of && " · original #" + row.reversal_of}
          </p>
          {row.notes}
          {admin &&
            !pending &&
            row.status === "recorded" &&
            (row.kind === "payment" || row.kind === "receipt") && (
              <button
                onClick={() =>
                  start(
                    row.kind === "payment" ? "reverse_payment" : "reverse",
                    row.id
                  )
                }
              >
                Reverse {row.kind}
              </button>
            )}
        </div>
      ))}
    </section>
  );
}

export function Reports({ section }: { section: string }) {
  const [filters, setFilters] = useState<Record<string, string>>({}),
    [data, setData] = useState<Report>(),
    [refs, setRefs] = useState<Refs>(),
    [error, setError] = useState("");
  const query = new URLSearchParams(
    Object.entries(filters).filter(([, value]) => value)
  ).toString();
  useEffect(() => {
    api
      .refs()
      .then(setRefs)
      .catch((e) => setError(message(e)));
  }, []);
  useEffect(() => {
    let live = true;
    setError("");
    setData(undefined);
    api
      .reports(query)
      .then((r) => {
        if (live) setData(r);
      })
      .catch((e) => {
        if (live) setError(message(e));
      });
    return () => {
      live = false;
    };
  }, [query]);
  const pay = section === "payments",
    claim = section === "reimbursements";
  const columns = keys.filter((k) =>
    pay
      ? ["total", "paid", "outstanding"].includes(k)
      : claim
      ? ["claimed", "expected", "received", "due"].includes(k)
      : true
  );
  const filter = (key: string) => ({
    value: filters[key] || "",
    onChange: (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) =>
      setFilters({ ...filters, [key]: e.target.value }),
  });
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>
            {pay ? "Payments" : claim ? "Reimbursements" : "Reconciliation"}
          </h1>
          <p>
            Simulation only · Approved invoices by issue date. Open an invoice
            to see its history.
          </p>
        </div>
        {data && (
          <a
            className="primary"
            href={"/api/invoices/reports/?export=csv&" + query}
          >
            Export CSV
          </a>
        )}
      </div>
      <div className="panel p-4 flex flex-wrap gap-3">
        <label>
          From
          <input type="date" {...filter("date_from")} />
        </label>
        <label>
          Through
          <input type="date" {...filter("date_to")} />
        </label>
        <label>
          Provider
          <select {...filter("provider")}>
            <option value="">All</option>
            {refs?.providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        {Object.entries({
          currency: ["EUR", "TRY", "USD"],
          payment_status: ["unpaid", "partially_paid", "paid"],
          claim_status: [
            "none",
            "pending",
            "partially_reimbursed",
            "reimbursed",
            "rejected",
          ],
        }).map(([k, options]) => (
          <label className="capitalize" key={k}>
            {words(k)}
            <select {...filter(k)}>
              <option value="">All</option>
              {options.map((o) => (
                <option key={o} value={o}>
                  {words(o)}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <ErrorBox error={error} />
      {!data && !error && <Loading />}
      {data &&
        Object.entries(data.totals).map(([unit, b]) => (
          <section className="panel p-4 stack" key={unit}>
            <h2>{unit} summary</h2>
            <Totals fields={columns} balances={b} unit={unit} />
          </section>
        ))}
      {data &&
        (!data.rows.length ? (
          <div className="panel empty">
            No approved invoices match these filters.
          </div>
        ) : (
          <div className="panel overflow-x-auto">
            <table>
              <thead>
                <tr>
                  <th>Invoice</th>
                  <th>Provider</th>
                  <th>Issue date</th>
                  <th>Payment</th>
                  <th>Claim</th>
                  {columns.map((k) => (
                    <th key={k}>{labels[k]}</th>
                  ))}
                  <th>Review flags</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => (
                  <tr
                    key={row.id}
                    onClick={() => (location.hash = "invoice/" + row.id)}
                  >
                    <td>
                      <a href={"#invoice/" + row.id}>{row.number}</a>
                    </td>
                    <td>{row.provider}</td>
                    <td>{row.issue_date}</td>
                    <td>
                      <Status value={row.payment_status} />
                    </td>
                    <td>
                      <Status value={row.claim_status} />
                    </td>
                    {columns.map((k) => (
                      <td key={k}>{amount(row[k], row.currency)}</td>
                    ))}
                    <td>{row.flags.map(words).join(" · ") || "Balanced"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
    </div>
  );
}
