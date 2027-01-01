# MedInvoice roadmap

Synthetic fixtures only. This portfolio demo makes no medical billing or privacy compliance claims. No real patients, credentials, transfers or insurer connections.

## Architecture and boundaries

A modular Django monolith owns authorization, validation and writes. PostgreSQL stores relational metadata and a private volume holds immutable PDF originals under generated keys. The API never returns a file path. The Next.js client consumes the same REST contract through a same-origin proxy. Start with Django sessions and CSRF so the browser needs no persistent API token. One shared workspace means every authorized reviewer can see every invoice. Introduce tenant scoping before any multi-organization use.

### Data model

- Phase 1 uses Django User and Group. Patient (synthetic reference, display name) and Provider (name) each have many invoices. Invoice optionally references one of each while incomplete. It has a protected uploader, original file, number, issue date, nonnegative decimal total, currency, timestamps and status. Phase 3 actions now control state changes.
- Phase 2 adds one ExtractionResult per Invoice and an indexed SHA-256 on Invoice. Reliable item suggestions live in JSON with source evidence. Phase 3 stores reviewed rows separately.
- Phase 3 adds append-only AuditLog (many per invoice, actor, timestamp, event and changed fields). Commit events and transitions together.
- Phase 5 adds Payment and Reimbursement (each many per invoice, decimal amount, currency, simulated reference, date and state). Limit claims to net payments on the invoice. Prevent double counting and currency mixing.

## Milestones and acceptance criteria

1. **Backend foundation (verified locally by project owner)** — Compose starts Django and PostgreSQL. A clean migration and repeatable seed produce synthetic records. Anonymous and unassigned users cannot read or write invoices. Staff and Admin can upload, list, inspect and edit metadata. Only Admin manages reference records through Django admin. Invalid PDF envelopes, oversized files, invalid amounts and unsupported states fail without exposing storage details. Automated API tests pass and Swagger describes the endpoints.
2. **Extraction and review (verified by owner on Docker and PostgreSQL, 25 tests passed)** — pypdf handles text fixtures and Tesseract handles scanned fixtures. Flag missing fields, inconsistent item sums and possible duplicates for human correction. Preserve originals and manual edits across retries.
3. **Approval and history (verified by owner with PostgreSQL, 38 passed and zero skipped)** — only Admin can approve reviewed, complete records. Reject invalid transitions and concurrent double approvals. Verify immutable history and locked approved metadata.
4. **Review interface (verified by owner, both browser tests passed)** — Next.js, React, TypeScript and Tailwind support login, queue, authorized preview and keyboard-friendly correction on desktop and mobile. Verify CSRF and denied preview access.
5. **Financial simulation (verified by owner using PostgreSQL and Playwright)** — synthetic partial payments and reimbursements reconcile against known balances. Reports separate currencies and flag mismatches. No external financial calls.
6. **Delivery (verified locally with a live worker and in hosted CI at `0dd3012`)** — Celery and Redis process retries idempotently. GitHub Actions runs migrations, integration and browser tests against clean services. Document Docker deployment, recovery, limitations and a synthetic portfolio walkthrough. Publishing requires separate approval.


## Phase 3 decisions

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> UnderReview : Submit confirmed data
    UnderReview --> Approved : Admin approves
    UnderReview --> Rejected : Admin gives reason
    Rejected --> Draft : Reopen
    Approved --> [*]
```

Staff and Admin can edit and review drafts, submit confirmed invoices, acknowledge warnings and reopen rejected invoices. Admin alone decides. For example, POST /api/invoices/1/review/ with `{"confirm":true}` on a complete draft, POST /api/invoices/1/submit/, then POST /api/invoices/1/approve/ as Admin. GET /api/invoices/1/audit/ shows actions.

InvoiceItem holds the reviewed description and Decimal amount in invoice currency. ExtractionSnapshot retains earlier successful candidates and evidence when a draft is retried. AuditLog records field names, states, actor ID, event time, reasons and acknowledged warnings. PostgreSQL protects event rows from updates and deletes with a trigger. Existing data is migrated without fabricating historical activity.

Verification includes a full state matrix, atomic rollback, concurrent approval, direct database audit writes and a synthetic walkthrough. Run `bash verify-phase6.sh` from the root. See the [workflow reference](WORKFLOWS.md) for examples and the legacy Under Review correction path.


## Phase 4 decisions

The Next.js App Router serves a role-aware workspace on port 3000. Browser requests use a same-origin /api/ rewrite. Django owns session cookies, CSRF, role checks, document access and every workflow mutation. Server-side counts and filtering cover all pages. A read-only reference endpoint supports deliberate patient and provider linking. The PDF endpoint streams the authorized original without publishing a storage path.

Run `bash verify-phase6.sh` to exercise the real services. Acceptance includes the backend regression suite with zero skips, frontend lint, strict TypeScript, production build, component tests, and isolated browser flows for Staff and Admin. The browser tests save screenshots on success. See the [dashboard walkthrough](../README.md#local-setup). Financial simulation is isolated in Phase 5.


## Phase 5 decisions

Approved invoice metadata remains frozen. An Admin records positive Payment or Reimbursement entries with references, dates, actors, notes and explicit currency. One current claim may receive multiple partial receipts. Reversals are linked entries. Approval status is independent of financial status. Staff have read-only financial access.

Each write takes the invoice row lock, validates the new entry against the ledger and appends an audit event in the same transaction. Reports derive current balances per currency and flag outstanding payments, unreceived reimbursements, rejected claims and coverage gaps. The CSV contains no document text or transaction notes.

Acceptance requires `bash verify-phase6.sh` to pass without skipped tests, including the PostgreSQL double-payment race and real-browser journey. For EUR 1234.56, payments of 1000.00 and 234.56 and receipts of 500.00 and 300.00 must leave 0.00 outstanding and 434.56 out of pocket. See the [financial walkthrough](WORKFLOWS.md#try-the-synthetic-journey) for endpoints and correction rules. Phase 6 extends this acceptance run to the asynchronous worker.


## Phase 6 · delivery and recovery

The extraction request commits a UUID, requester, status, attempt count and deadline on ExtractionResult. Redis carries identifiers only. An idempotent Celery worker applies results behind an invoice lock and a separate recovery process checks deadlines. The dashboard polls with backoff. The isolated verifier and GitHub Actions run the same build and acceptance checks, including non-eager extraction and browser tests. No deployment step is configured.

The Phase 6 Docker verification passed 55 backend, 7 frontend and 2 browser tests with zero skips or failures. Live worker checks passed for German and English digital PDFs, scanned OCR, retry, manual edits and approval. GitHub Actions passed at `0dd3012`. These results precede the pre-publication dependency and CI updates. Run `bash verify-phase6.sh` again after upgrading. Browser PDF rendering and a complete dependency audit remain separate checks.
