import { InvoiceFinance } from "./Finance";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ExternalLink, Trash2, ScanText, Plus } from "lucide-react";
import {
  api,
  base,
  Entry,
  Extraction,
  Fields,
  Refs,
  Review,
  User,
  itemSum,
  pollDelay,
  message,
  RequestError,
} from "../lib/api";
import { Badge, Currency, Loading, ErrorBox } from "./common";

type Data = {
  review: Review;
  refs: Refs;
  history: Entry[];
  ex: Extraction | null;
};
type Action = Parameters<typeof api.write>[1];
const fields = [
  "number",
  "issue_date",
  "total",
  "currency",
  "patient_reference",
  "provider_name",
  "items",
] as const;
const names = {
  number: "Invoice number",
  issue_date: "Issue date",
  total: "Total",
  currency: "Currency",
  provider_name: "Provider",
  patient_reference: "Patient reference",
  items: "Line items",
};
function formOf({ invoice: i }: Review): Fields {
  return {
    number: i.number,
    issue_date: i.issue_date,
    total: i.total,
    currency: i.currency,
    patient: i.patient,
    provider: i.provider,
    items: i.items,
  };
}
export default function Workspace({ id, user }: { id: number; user: User }) {
  const [data, setData] = useState<Data>(),
    [form, setForm] = useState<Fields>(),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [reason, setReason] = useState("");
  const [working, setWorking] = useState<Action>(),
    lock = useRef(false);
  const [rejecting, setRejecting] = useState(false),
    [rejection, setRejection] = useState("");
  const load = useCallback(
    async (reset: boolean) => {
      const [review, refs, history, ex] = await Promise.all([
        api.review(id),
        api.refs(),
        api.history(id),
        api.extraction(id),
      ]);
      setData({ review, refs, history, ex });
      if (reset) setForm(formOf(review));
    },
    [id]
  );
  useEffect(() => {
    load(true).catch((e) => setError(message(e)));
  }, [load]);
  const active =
    data?.ex?.status === "queued" || data?.ex?.status === "processing";
  const [pollRound, setPollRound] = useState(0);
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (!active || working) return;
    let cancelled = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const job = await api.extraction(id);
        if (cancelled) return;
        if (!job || job.status === "succeeded" || job.status === "failed") {
          await load(false);
          return;
        }
        setData((previous) => previous && { ...previous, ex: job });
      } catch (e) {
        if (!cancelled) setError(message(e));
      }
      if (cancelled) return;
      if (++attempt >= 50) setPaused(true);
      else timer = setTimeout(poll, pollDelay(attempt));
    }
    timer = setTimeout(poll, pollDelay(0));
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id, active, data?.ex?.job_id, load, working, pollRound]);
  async function act(action: Action, body?: unknown) {
    if (lock.current) return;
    if (
      action === "approve" &&
      !window.confirm("Approve this invoice? Approved values become read-only.")
    )
      return;
    lock.current = true;
    setPaused(false);
    setWorking(action);
    setError("");
    setNotice("");
    try {
      await api.write(id, action, body);
      await load(action !== "extraction");
      setRejecting(false);
      setReason("");
      setRejection("");
      setNotice(
        {
          edit: "Draft saved.",
          review: "Review confirmed.",
          approve: "Invoice approved.",
          submit: "Submitted for review.",
          reject: "Invoice rejected.",
          acknowledge: "Warnings acknowledged.",
          reopen: "Draft reopened.",
          extraction: "",
        }[action]
      );
    } catch (e) {
      setError(
        message(e) +
          (e instanceof RequestError && e.status === 409
            ? " The state changed. Your input has been retained."
            : "")
      );
      try {
        await load(false);
      } catch {
        /* Keep the original error and unsaved values. */
      }
    } finally {
      lock.current = false;
      setWorking(undefined);
    }
  }
  if (!data || !form)
    return error ? (
      <>
        <ErrorBox error={error} />
        <button onClick={() => location.reload()}>Reload</button>
      </>
    ) : (
      <Loading />
    );
  const { review, refs, history, ex } = data,
    { invoice: i, warnings } = review;
  const draft = i.status === "draft",
    pending = i.status === "under_review",
    busy = !!working,
    dirty = JSON.stringify(form) !== JSON.stringify(formOf(review));
  const unacked = warnings.some((w) => !i.acknowledged.includes(w));
  const pdf = "/api/" + base(id) + "preview/";
  const change = (v: Partial<Fields>) => {
    setForm({ ...form, ...v });
    setNotice("");
  };
  function accept(k: (typeof fields)[number]) {
    const v = ex?.candidates[k];
    if (v == null) return;
    setError("");
    if (k === "patient_reference" || k === "provider_name") {
      const patient = k === "patient_reference";
      const match = patient
        ? refs.patients.find((r) => r.reference === v)
        : refs.providers.find((r) => r.name === v);
      if (!match) {
        setError(
          "No exact match. Select an existing record or ask an Admin to create it."
        );
        return;
      }
      change(patient ? { patient: match.id } : { provider: match.id });
    } else change({ [k]: v });
  }
  const sum = itemSum(form.items);
  return (
    <>
      <a className="link mb-4" href="#invoices">
        <ArrowLeft size={16} /> Invoices
      </a>
      <div className="heading">
        <div className="flex gap-3 flex-wrap items-center">
          <h1>{i.number || "Invoice #" + id}</h1>
          <Badge status={i.status} />
        </div>
        <span className="muted">
          {i.reviewed && !dirty
            ? "Human review confirmed"
            : dirty
            ? "Unsaved changes"
            : "Awaiting human review"}
        </span>
      </div>
      <div className="split">
        <section className="panel preview">
          <div className="toolbar">
            <h2>Original PDF</h2>
            <a className="link" href={pdf} target="_blank" rel="noreferrer">
              Open PDF <ExternalLink size={15} />
            </a>
          </div>
          <iframe title="Invoice PDF" src={pdf} />
        </section>
        <div className="stack min-w-0">
          <div className="feedback">
            <ErrorBox error={error} />
            {notice && (
              <div role="status" className="notice">
                {notice}
              </div>
            )}
          </div>
          <section className="panel stack p-5">
            <div className="row">
              <h2>Extraction</h2>
              {draft && (
                <button
                  disabled={
                    busy ||
                    (active &&
                      (!ex?.expires_at ||
                        Date.parse(ex.expires_at) > Date.now()))
                  }
                  onClick={() => act("extraction")}
                >
                  <ScanText size={16} />
                  {ex ? "Retry extraction" : "Extract PDF"}
                </button>
              )}
            </div>
            <div role="status" aria-label="Extraction job" className="stack">
              {working === "extraction" ? (
                <p>Requesting extraction…</p>
              ) : !ex ? (
                <p>
                  Ready to extract. Review each suggestion before confirming.
                </p>
              ) : (
                <>
                  <p>
                    {ex.status === "succeeded"
                      ? "Completed · " + ex.method
                      : ex.status === "failed"
                      ? "Failed · " +
                        ex.error.replaceAll("_", " ") +
                        ". Retry when ready."
                      : ex.status === "queued"
                      ? "Queued · Waiting for a worker"
                      : "Processing · Reading PDF and checking for scans"}
                  </p>
                  <p className="text-xs">
                    Job {ex.job_id.slice(0, 8)} · Attempts {ex.attempts}
                  </p>
                </>
              )}
            </div>
            {active && paused && (
              <button
                onClick={() => {
                  setPaused(false);
                  setPollRound((n) => n + 1);
                }}
              >
                Resume status checks
              </button>
            )}
            {ex?.status === "succeeded" && (
              <div>
                <h3>Extracted candidates</h3>
                {fields.map((k) => {
                  const value = ex.candidates[k];
                  return (
                    <div className="candidate" key={k}>
                      <details>
                        <summary>
                          {names[k]} ·{" "}
                          <b>
                            {Array.isArray(value)
                              ? value.length + " rows"
                              : value ?? "Not found"}
                          </b>
                        </summary>
                        {Array.isArray(value) &&
                          value.map((v, n) => (
                            <p key={n}>
                              {v.description} — {v.amount}
                            </p>
                          ))}
                        {ex.evidence[k]?.map((s, n) => (
                          <p key={n}>
                            Page {s.page} · {s.excerpt}
                          </p>
                        ))}
                      </details>
                      {draft && value != null && (
                        <button
                          disabled={busy}
                          aria-label={"Use " + names[k]}
                          onClick={() => accept(k)}
                        >
                          Use
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
          <section className="panel stack p-5">
            <h2>{draft ? "Review values" : "Invoice details"}</h2>
            <fieldset disabled={!draft || busy} className="stack">
              <div className="fieldgrid">
                <label>
                  Invoice number
                  <input
                    value={form.number}
                    maxLength={64}
                    onChange={(e) => change({ number: e.target.value })}
                  />
                </label>
                <label>
                  Issue date
                  <input
                    type="date"
                    value={form.issue_date ?? ""}
                    onChange={(e) =>
                      change({ issue_date: e.target.value || null })
                    }
                  />
                </label>
                <label>
                  Provider
                  <select
                    value={form.provider ?? ""}
                    onChange={(e) =>
                      change({ provider: Number(e.target.value) || null })
                    }
                  >
                    <option value="">Select provider</option>
                    {refs.providers.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Patient reference
                  <select
                    value={form.patient ?? ""}
                    onChange={(e) =>
                      change({ patient: Number(e.target.value) || null })
                    }
                  >
                    <option value="">Select patient</option>
                    {refs.patients.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.reference}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Total
                  <input
                    inputMode="decimal"
                    placeholder="0.00"
                    value={form.total ?? ""}
                    onChange={(e) => change({ total: e.target.value || null })}
                  />
                </label>
                <Currency
                  value={form.currency}
                  onChange={(currency) => change({ currency })}
                />
              </div>
              <div className="row">
                <h3>Line items</h3>
                {draft && (
                  <button
                    onClick={() =>
                      change({
                        items: [...form.items, { description: "", amount: "" }],
                      })
                    }
                  >
                    <Plus size={15} /> Add item
                  </button>
                )}
              </div>
              {form.items.map((item, n) => (
                <div key={n} className="item">
                  {(["description", "amount"] as const).map((key) => (
                    <input
                      key={key}
                      aria-label={key + " " + (n + 1)}
                      placeholder={key}
                      value={item[key]}
                      onChange={(e) =>
                        change({
                          items: form.items.map((row, index) =>
                            n === index
                              ? { ...row, [key]: e.target.value }
                              : row
                          ),
                        })
                      }
                    />
                  ))}
                  {draft && (
                    <button
                      aria-label={"Remove item " + (n + 1)}
                      onClick={() =>
                        change({ items: form.items.filter((_, j) => n !== j) })
                      }
                    >
                      <Trash2 size={15} />
                    </button>
                  )}
                </div>
              ))}
              <p>
                {form.items.length
                  ? "Item sum · " +
                    (sum ?? "Check amounts") +
                    " " +
                    form.currency
                  : "No line items"}
              </p>
              {draft && (
                <div className="actions">
                  <button disabled={!dirty} onClick={() => act("edit", form)}>
                    Save draft
                  </button>
                  <button
                    className="primary"
                    disabled={active || (!dirty && i.reviewed)}
                    onClick={() => act("review", { ...form, confirm: true })}
                  >
                    Confirm review
                  </button>
                </div>
              )}
            </fieldset>
          </section>
          {warnings.length > 0 && (
            <section className="panel stack p-5 warning">
              <h2>{unacked ? "Review alerts" : "Acknowledged alerts"}</h2>
              {warnings.map((w) => (
                <div key={w}>{w.replaceAll("_", " ")}</div>
              ))}
              {unacked && i.reviewed && !dirty && (pending || draft) && (
                <>
                  <label>
                    Explanation
                    <textarea
                      maxLength={300}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </label>
                  <button
                    disabled={busy || !reason.trim()}
                    onClick={() => act("acknowledge", { reason, warnings })}
                  >
                    Acknowledge warnings
                  </button>
                </>
              )}
            </section>
          )}
          <div className="actions">
            {draft && (
              <button
                className="primary"
                disabled={busy || !i.reviewed || dirty || unacked}
                onClick={() => act("submit")}
              >
                Submit for review
              </button>
            )}
            {pending && user.role === "Staff" && (
              <p>Awaiting an Admin decision.</p>
            )}
            {pending && user.role === "Admin" && (
              <>
                <button
                  disabled={busy}
                  onClick={() => {
                    setRejecting(!rejecting);
                    setRejection("");
                  }}
                >
                  {rejecting ? "Cancel" : "Reject"}
                </button>
                {!rejecting && (
                  <button
                    className="primary"
                    disabled={busy || unacked || !i.reviewed}
                    onClick={() => act("approve")}
                  >
                    Approve
                  </button>
                )}
                {rejecting && (
                  <>
                    <label>
                      Rejection reason
                      <textarea
                        maxLength={300}
                        value={rejection}
                        onChange={(e) => setRejection(e.target.value)}
                      />
                    </label>
                    <button
                      className="danger"
                      disabled={busy || !rejection.trim()}
                      onClick={() => act("reject", { reason: rejection })}
                    >
                      Confirm rejection
                    </button>
                  </>
                )}
              </>
            )}
            {i.status === "rejected" && (
              <button disabled={busy} onClick={() => act("reopen")}>
                Reopen draft
              </button>
            )}
          </div>
          {i.status === "approved" && (
            <InvoiceFinance
              id={id}
              admin={user.role === "Admin"}
              refresh={() => load(false)}
            />
          )}
          <section className="panel stack p-5">
            <h2>Audit history</h2>
            {[...history].reverse().map((event) => (
              <div className="event" key={event.id}>
                <b>{event.action.replaceAll("_", " ")}</b> · {event.actor_name}
                <p>
                  {new Date(event.timestamp).toLocaleString()}{" "}
                  {event.reason && " · " + event.reason}
                </p>
              </div>
            ))}
          </section>
        </div>
      </div>
    </>
  );
}
