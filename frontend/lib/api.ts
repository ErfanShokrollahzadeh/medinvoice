export const labels = {
  draft: "Draft",
  under_review: "Under Review",
  approved: "Approved",
  rejected: "Rejected",
};
export type Status = keyof typeof labels;
export type User = { username: string; role: "Staff" | "Admin" };
export type Item = { description: string; amount: string };
export type Fields = {
  number: string;
  issue_date: string | null;
  provider: number | null;
  patient: number | null;
  total: string | null;
  currency: string;
  items: Item[];
};
export type Invoice = Fields & {
  id: number;
  status: Status;
  provider_name: string | null;
  patient_reference: string | null;
  created_at: string;
  reviewed: boolean;
  acknowledged: string[];
};
export type Candidate = {
  number: string | null;
  issue_date: string | null;
  provider_name: string | null;
  patient_reference: string | null;
  total: string | null;
  currency: string | null;
  items: Item[] | null;
};
export type Extraction = {
  started_at: string;
  method: string;
  status: "queued" | "processing" | "failed" | "succeeded";
  job_id: string;
  attempts: number;
  expires_at: string | null;
  warnings: string[];
  duplicates: string[];
  error: string;
  candidates: Candidate;
  evidence: Record<string, { page: number; excerpt: string }[]>;
};
export type Review = { invoice: Invoice; warnings: string[] };
export type Entry = {
  id: number;
  actor_name: string;
  action: string;
  timestamp: string;
  reason: string;
  changed_fields: string[];
};
export type Refs = {
  patients: { id: number; reference: string }[];
  providers: { id: number; name: string }[];
};
export type Summary = Record<Status, number>;
type Queue = { count: number; results: Invoice[] };
export class RequestError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}
export const message = (e: unknown) =>
  e instanceof Error ? e.message : "Request failed. Please retry.";
function describe(value: unknown): string {
  if (Array.isArray(value)) return value.map(describe).join(", ");
  if (value && typeof value === "object")
    return Object.entries(value)
      .map(
        ([k, v]) =>
          (k === "detail" ? "" : k.replaceAll("_", " ") + ": ") + describe(v)
      )
      .join(" · ");
  return String(value);
}
async function request<T>(
  path: string,
  method = "GET",
  body?: unknown
): Promise<T> {
  const form = body instanceof FormData;
  const token = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)?.[1] ?? "";
  const r = await fetch("/api/" + path, {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      ...(method === "GET" ? {} : { "X-CSRFToken": token }),
      ...(body && !form ? { "Content-Type": "application/json" } : {}),
    },
    body: form ? body : JSON.stringify(body),
  });
  const result = await r.json().catch(() => null);
  if (!r.ok) {
    if (r.status === 403 && path !== "session/")
      window.dispatchEvent(new Event("session-check"));
    throw new RequestError(
      r.status,
      result?.error
        ? String(result.error).replaceAll("_", " ")
        : result
        ? describe(result)
        : "Request failed (" + r.status + "). Refresh and retry."
    );
  }
  if (!result) throw new RequestError(502, "Unexpected response from server.");
  return result as T;
}
export const base = (id: number) => "invoices/" + id + "/";
export type FinanceKind =
  | "payment"
  | "reverse_payment"
  | "claim"
  | "receipt"
  | "reverse"
  | "reject"
  | "void";
export type Balances = Record<
  | "paid"
  | "outstanding"
  | "claimed"
  | "expected"
  | "received"
  | "due"
  | "out_of_pocket"
  | "total",
  string
>;
export type FinancialRow = Balances & {
  id: number;
  number: string;
  provider: string;
  issue_date: string;
  currency: string;
  payment_status: string;
  claim_status: string;
  claim_id: number | null;
  flags: string[];
};
export type Transaction = {
  id: number;
  kind: FinanceKind;
  date: string;
  amount: string;
  expected: string | null;
  currency: string;
  actor: string;
  notes: string;
  status: string;
  reference: string;
  reversal_of: number | null;
};
export type Ledger = { summary: FinancialRow; history: Transaction[] };
export type Report = { rows: FinancialRow[]; totals: Record<string, Balances> };
export type FinanceInput = {
  kind: FinanceKind;
  reference: string;
  date: string;
  notes: string;
  currency: string;
  target?: number;
  amount?: string;
  expected?: string;
};
export const api = {
  finances: (id: number) => request<Ledger>(base(id) + "finance/"),
  record: (id: number, data: FinanceInput) =>
    request<Ledger>(base(id) + "finance/", "POST", data),
  reports: (query: string) => request<Report>("invoices/reports/?" + query),
  session: () => request<{ user: User | null }>("session/"),
  login: (username: string, password: string) =>
    request<{ user: User }>("session/", "POST", { username, password }),
  logout: () => request("session/", "DELETE"),
  summary: () => request<Summary>("invoices/summary/"),
  queue: (search: string, status: string, page: number, size: number) =>
    request<Queue>(
      "invoices/?" +
        new URLSearchParams({
          search,
          status,
          page: String(page),
          page_size: String(size),
        })
    ),
  upload: (body: FormData) => request<Invoice>("invoices/", "POST", body),
  refs: () => request<Refs>("invoices/references/"),
  review: (id: number) => request<Review>(base(id) + "review/"),
  history: (id: number) => request<Entry[]>(base(id) + "audit/"),
  extraction: (id: number) =>
    request<Extraction>(base(id) + "extraction/").catch((e) => {
      if (e instanceof RequestError && e.status === 404) return null;
      throw e;
    }),
  write: (
    id: number,
    action:
      | "review"
      | "extraction"
      | "submit"
      | "approve"
      | "reject"
      | "reopen"
      | "acknowledge"
      | "edit",
    body?: unknown
  ) =>
    action === "edit"
      ? request<Invoice>(base(id), "PATCH", body)
      : request<Review | Invoice | Extraction>(
          base(id) + action + "/",
          "POST",
          body
        ),
};
export function amount(value: string | null, currency: string) {
  return value === null || value === ""
    ? "—"
    : value.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + " " + currency;
}
export function itemSum(items: Item[]) {
  let sum = 0n;
  for (const { amount } of items) {
    if (!/^\d{1,10}(\.\d{1,2})?$/.test(amount)) return null;
    const [whole, fraction = ""] = amount.split(".");
    sum += BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
  }
  return String(sum / 100n) + "." + String(sum % 100n).padStart(2, "0");
}
export function validateFile(file: File) {
  if (
    !file.name.toLowerCase().endsWith(".pdf") ||
    file.type !== "application/pdf"
  )
    return "Choose a PDF document.";
  if (!file.size || file.size > 5 * 1024 * 1024)
    return "Choose a nonempty PDF up to 5 MiB.";
  return "";
}

export function pollDelay(attempt: number) {
  return Math.min(8000, 1000 * 2 ** Math.min(attempt, 3));
}
