# Review and finance reference

Synthetic data only. See the [README](../README.md) for startup.

### State and permission rules

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> UnderReview : Submit confirmed data
    UnderReview --> Approved : Admin approves
    UnderReview --> Rejected : Admin gives reason
    Rejected --> Draft : Reopen
    Approved --> [*]
```

All paths in this table follow `/api/invoices/{id}/`. Admin means an active Django superuser. Staff means an active member of the Staff group. Both can read every invoice in this synthetic workspace.

| Method and suffix | Allowed role | Behavior |
| --- | --- | --- |
| PATCH on invoice | Both | Draft fields and optional items only |
| POST extraction/ | Both | Draft only, invalidates previous confirmation |
| GET review/ | Both | Current invoice and sorted warnings |
| POST review/ | Both | Confirm complete draft data, with optional corrections |
| POST acknowledge/ | Both | Confirm current warnings with reason after review, before approval |
| POST submit/ | Both | Confirmed Draft to Under Review |
| POST approve/ | Admin | Under Review to Approved after checks |
| POST reject/ | Admin | Under Review to Rejected with a reason |
| POST reopen/ | Both | Rejected to Draft, clears confirmation |
| GET audit/ | Both | Chronological read-only history |

Uploads always start in Draft. Remove status from old POST and PATCH payloads. Under Review is frozen for a decision. Legacy Under Review records without confirmation require Admin rejection and reopening before review. Approved records have no edit or retry path. API errors use 400 for invalid input or missing prerequisites, 403 for denied roles, 404 for missing invoices and 409 for incompatible state or concurrent attempts.

### Manual Swagger walkthrough

1. Upload german.pdf and run extraction. Inspect the document and candidate evidence. In Django admin find or create synthetic patient SYN-001 and provider Beispiel Klinik. Substitute their actual IDs below.
2. POST review/ with a JSON body. Selected candidate values are copied into the draft. To correct a candidate, remove its name from accept and provide the corrected field directly. A fully manual draft can use `{"confirm":true}` once complete.

```json
{
  "confirm": true,
  "patient": 1,
  "provider": 1,
  "accept": ["number", "issue_date", "currency", "total", "items"]
}
```

3. To edit rows, PATCH the draft with e.g. `{"items":[{"description":"Synthetic service","amount":"1234.56"}]}`. Sending items replaces all rows, omitting them preserves them, and an empty list clears them. Up to 200 nonnegative rows are allowed. Their Decimal sum must equal total. Every draft edit requires another review.
4. If GET review/ returns warnings, POST acknowledge/ with the exact returned list, e.g. `{"warnings":["identical_file","same_provider_number"],"reason":"Checked synthetic repeat against original"}`. Keep reasons short and free of document text, personal data and secrets. The server rechecks duplicate and extraction warnings at approval. New warnings require acknowledgement. Extraction warnings remain visible after manual correction.
5. POST submit/ with no body. Log in as Admin and POST approve/ with no body. Alternatively POST reject/ with `{"reason":"Correct the item amounts"}`, then POST reopen/ before editing.
6. GET audit/ to see actor IDs, timestamps, changed field names, state transitions and reasons. Related events and mutations commit together. No raw extraction text is copied to history. PostgreSQL rejects audit row updates and deletes. This does not provide tamper-proof storage against a database administrator.

Approval requires a confirmed number, issue date, patient with reference, provider, currency and positive total. Neither extraction nor submission automatically approves anything. The same Admin can review and decide. The demo does not enforce separation of duties.


### Try the synthetic journey

Open [Payments](http://127.0.0.1:3000/#payments) as Admin and select a newly approved EUR 1,234.56 invoice. Follow the German fixture walkthrough below to make one if needed. Scroll to Simulated finances. Confirm each entry and use the current date. The claim below deliberately includes a 200.00 coverage gap.

| Action | Unique reference | Amount EUR | Expected EUR | Outstanding EUR | Out of pocket EUR |
| --- | --- | ---: | ---: | ---: | ---: |
| Record payment | PAY-A | 1000.00 | | 234.56 | 1000.00 |
| Record payment | PAY-B | 234.56 | | 0.00 | 1234.56 |
| Open claim | CLAIM-A | 1000.00 | 800.00 | 0.00 | 1234.56 |
| Record receipt | RCPT-A | 500.00 | | 0.00 | 734.56 |
| Record receipt | RCPT-B | 300.00 | | 0.00 | 434.56 |

Open [Reconciliation](http://127.0.0.1:3000/#reports) to verify that payment is paid and the claim is reimbursed. The remaining reimbursement due is zero. The coverage gap flag remains because expected is lower than claimed. 234.56 was never claimed. The invoice approval state stays approved.

### Rules and access

- Staff and Admin can inspect approved invoice balances, history, reports and CSV. Only active Admin superusers may record entries. All requests use the existing session and CSRF flow. Use synthetic references and notes only.
- Each reference is an idempotency key, unique across operation types within one invoice, case-insensitive. Retry with the same reference. HTTP 409 means the reference or current state conflicts. Check history before choosing another reference. HTTP 400 indicates invalid amounts, fields or dates. Denied access returns 403.
- Send positive decimal strings with at most two fractional digits and the exact invoice currency. No conversion is performed. Payment status is unpaid, partially_paid or paid. Outstanding equals approved total minus net payments. Net out of pocket equals net payments minus net receipts and excludes unpaid amounts.
- One active claim per invoice. Expected must be positive and no greater than claimed. Claimed cannot exceed net payments at recording time. Receipts are allocated to that claim and capped at expected. Status is none, pending, partially_reimbursed, reimbursed or rejected. Rejected and void claims leave active balances and remain in history. A replacement uses a new reference.
- Dates are calendar dates through today UTC. Receipts cannot predate the claim. Corrections cannot predate the original. Balances reflect posting order. To correct an amount, reverse the entire entry and record a replacement. Reverse all receipts before rejection or void. Void the claim before reversing a payment if that reversal would reduce paid below claimed. All corrections require a short reason in notes.
- backend/invoices/finance.py locks the approved invoice with select_for_update before checking balances and references. Payment and Reimbursement rows and their audit events commit atomically. PostgreSQL triggers prevent updates and deletes. The audit stores a model and entry ID, actor and action, with reasons for corrections. Reads use a consistent PostgreSQL snapshot. Reconciliation is computed from immutable entries, so there is no separately editable balance.
- frontend/components/Finance.tsx renders reports and the invoice history. The typed client sends string values. Money calculations run in Python Decimal. The portfolio report loads all matching approved invoices in memory and is intended for small synthetic datasets.

### REST contract

GET /api/invoices/{id}/finance/ returns summary and history. POST to the same path appends an entry and returns updated balances with HTTP 201. Every command includes kind, date, currency and reference. A payment example:

```json
{"kind":"payment","date":"2026-10-01","currency":"EUR","reference":"PAY-A","amount":"1000.00"}
```

| kind | Additional fields |
| --- | --- |
| payment | amount |
| claim | amount (claimed), expected |
| receipt | amount, target (active claim ID) |
| reverse_payment | target (payment ID), notes |
| reverse | target (receipt ID), notes |
| reject or void | target (active claim ID), notes |

GET /api/invoices/reports/ returns rows and totals keyed by currency. Filters are inclusive date_from and date_to on invoice issue dates, provider ID, currency, payment_status and claim_status. These select invoices with current balances and do not reconstruct historical balances. Each currency has its own totals. Outstanding payments, expected receipts, coverage gaps and rejections are flagged. For example, `/api/invoices/reports/?currency=EUR&payment_status=paid&export=csv` exports only paid EUR invoices. CSV fields are quoted and free-text invoice numbers and providers are prefixed with an apostrophe to prevent formula interpretation.

