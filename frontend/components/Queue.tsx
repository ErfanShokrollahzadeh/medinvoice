import { useEffect, useState } from "react";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  FileText,
  Clock3,
  CircleCheck,
  CircleX,
  Search,
  Upload,
  Inbox,
} from "lucide-react";
import {
  api,
  amount,
  labels,
  message,
  Summary,
  Status,
  Invoice,
} from "../lib/api";
import { Badge, ErrorBox, Loading } from "./common";

const icons = {
  draft: FileText,
  under_review: Clock3,
  approved: CircleCheck,
  rejected: CircleX,
};
const states = Object.keys(labels) as Status[];
export function Cards({ counts }: { counts: Summary }) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <div className="cards">
      {states.map((key) => {
        const Icon = icons[key];
        return (
          <a
            key={key}
            className={"panel stat " + key}
            href={"#invoices/" + key}
          >
            <span className="staticon">
              <Icon size={20} />
            </span>
            <span>{labels[key]}</span>
            <strong>{counts[key]}</strong>
            <div className="track">
              <i
                style={{
                  width: (total ? (100 * counts[key]) / total : 0) + "%",
                }}
              />
            </div>
          </a>
        );
      })}
    </div>
  );
}
export default function Queue({
  overview,
  initial,
}: {
  overview: boolean;
  initial: string;
}) {
  const [search, setSearch] = useState(""),
    [status, setStatus] = useState(initial),
    [page, setPage] = useState(1);
  const [data, setData] = useState<{
      count: number;
      results: Invoice[];
    } | null>(null),
    [counts, setCounts] = useState<Summary | null>(null);
  const [error, setError] = useState(""),
    [reload, retry] = useState(0);
  const size = overview ? 6 : 10;
  useEffect(() => {
    let live = true;
    setData(null);
    setError("");
    const timer = setTimeout(
      () =>
        Promise.all([
          api.queue(search, status, page, size),
          overview ? api.summary() : null,
        ])
          .then(([q, c]) => {
            if (live) {
              setData(q);
              setCounts(c);
            }
          })
          .catch((e) => {
            if (live) setError(message(e));
          }),
      search ? 250 : 0
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [search, status, page, size, overview, reload]);
  return (
    <>
      <div className="heading">
        <div>
          <h1>{overview ? "Overview" : "Invoices"}</h1>
          <p>
            {overview
              ? "Track invoices across your review workflow."
              : "Find a document or open it for review."}
          </p>
        </div>
        <a className="primary" href="#upload">
          <Upload size={17} /> Upload PDF
        </a>
      </div>
      {overview && counts && <Cards counts={counts} />}
      <section className="panel overflow-hidden">
        <div className="toolbar">
          <h2>
            {overview ? "Recent invoices" : "All invoices"}{" "}
            {data && <small>{data.count}</small>}
          </h2>
          {overview ? (
            <a className="link" href="#invoices">
              View all <ArrowRight size={16} />
            </a>
          ) : (
            <div className="filters">
              <label className="search">
                <Search size={17} />
                <input
                  type="search"
                  aria-label="Search invoices"
                  placeholder="Number, provider or patient"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                />
              </label>
              <select
                aria-label="Filter status"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All statuses</option>
                {states.map((s) => (
                  <option key={s} value={s}>
                    {labels[s]}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
        {error ? (
          <div className="p-5">
            <ErrorBox error={error} />
            <button onClick={() => retry((x) => x + 1)}>Retry</button>
          </div>
        ) : !data ? (
          <Loading />
        ) : !data.count ? (
          <div className="empty">
            <Inbox />
            <h2>
              {search || status ? "No matching invoices" : "No invoices yet"}
            </h2>
            <p>
              {search || status
                ? "Try another search or filter."
                : "Upload a synthetic PDF to get started."}
            </p>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table>
                <thead>
                  <tr>
                    {[
                      "Invoice",
                      "Provider",
                      "Patient ref.",
                      "Issue date",
                      "Amount",
                      "Status",
                      "",
                    ].map((k) => (
                      <th key={k}>{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.results.map((row) => (
                    <tr
                      key={row.id}
                      onClick={() => (location.hash = "invoice/" + row.id)}
                    >
                      <td>
                        <a href={"#invoice/" + row.id}>
                          <FileText size={17} />
                          {row.number || "Draft #" + row.id}
                        </a>
                      </td>
                      <td>{row.provider_name || "—"}</td>
                      <td>{row.patient_reference || "—"}</td>
                      <td>{row.issue_date || "—"}</td>
                      <td>{amount(row.total, row.currency)}</td>
                      <td>
                        <Badge status={row.status} />
                      </td>
                      <td>
                        <ChevronRight size={16} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!overview && (
              <div className="pager">
                <span>
                  {(page - 1) * size + 1}–{Math.min(page * size, data.count)} of{" "}
                  {data.count}
                </span>
                <button
                  aria-label="Previous page"
                  disabled={page === 1}
                  onClick={() => setPage(page - 1)}
                >
                  <ChevronLeft size={16} />
                </button>
                {page}
                <button
                  aria-label="Next page"
                  disabled={page * size >= data.count}
                  onClick={() => setPage(page + 1)}
                >
                  <ChevronRight size={16} />
                </button>
              </div>
            )}
          </>
        )}
      </section>
    </>
  );
}
