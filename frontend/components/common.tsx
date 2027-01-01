import { Activity, AlertCircle, LoaderCircle } from "lucide-react";
import { labels, Status } from "../lib/api";
export function Brand() {
  return (
    <div className="brand">
      <span>
        <Activity size={24} />
      </span>
      MedInvoice
    </div>
  );
}
export function Badge({ status }: { status: Status }) {
  return (
    <span className={"badge " + status}>
      <i />
      {labels[status]}
    </span>
  );
}
export function ErrorBox({ error }: { error: string }) {
  return error ? (
    <div className="alert" role="alert">
      <AlertCircle size={18} />
      {error}
    </div>
  ) : null;
}
export function Loading({ text = "Loading workspace…" }: { text?: string }) {
  return (
    <div className="loading" role="status">
      <LoaderCircle
        className="animate-spin motion-reduce:animate-none"
        size={18}
      />
      {text}
    </div>
  );
}
export function Currency({
  value,
  onChange,
  disabled = false,
}: {
  value: string;
  onChange: (s: string) => void;
  disabled?: boolean;
}) {
  return (
    <label>
      Currency
      <select
        disabled={disabled}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {["EUR", "USD", "TRY"].map((c) => (
          <option key={c}>{c}</option>
        ))}
      </select>
    </label>
  );
}
