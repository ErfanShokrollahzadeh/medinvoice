import { useState } from "react";
import { CloudUpload, FileText } from "lucide-react";
import { api, message, validateFile } from "../lib/api";
import { Currency, ErrorBox, Loading } from "./common";

export default function Upload() {
  const [file, setFile] = useState<File>(),
    [currency, setCurrency] = useState("EUR"),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [over, setOver] = useState(false);
  function select(f?: File) {
    if (!f || busy) return;
    const issue = validateFile(f);
    setError(issue);
    setFile(issue ? undefined : f);
  }
  async function send() {
    if (!file || busy) return;
    const body = new FormData();
    body.append("document", file);
    body.append("currency", currency);
    setBusy(true);
    setError("");
    try {
      const invoice = await api.upload(body);
      location.hash = "invoice/" + invoice.id;
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="max-w-2xl mx-auto stack">
      <div>
        <h1 id="upload-title">Upload invoice</h1>
        <p>Create a draft from one synthetic PDF.</p>
      </div>
      <section className="panel stack p-6" aria-labelledby="upload-title">
        <label
          className={"drop " + (over ? "over" : "")}
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            select(e.dataTransfer.files[0]);
          }}
        >
          <input
            type="file"
            className="sr-only"
            aria-label="Choose PDF"
            accept="application/pdf,.pdf"
            disabled={busy}
            onChange={(e) => {
              select(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
          {file ? (
            <>
              <FileText size={32} />
              {file.name}
              <p>Click to replace</p>
            </>
          ) : (
            <>
              <CloudUpload size={34} />
              Drop a PDF here or browse files<p>PDF only · Maximum 5 MiB</p>
            </>
          )}
        </label>
        <Currency value={currency} onChange={setCurrency} disabled={busy} />
        <ErrorBox error={error} />
        {busy ? (
          <Loading text="Uploading PDF…" />
        ) : (
          <button className="primary" disabled={!file} onClick={send}>
            Upload and open draft
          </button>
        )}
      </section>
    </div>
  );
}
