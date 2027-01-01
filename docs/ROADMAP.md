# MedInvoice roadmap

Synthetic fixtures only. This portfolio demo makes no medical billing or privacy compliance claims. No real patients, credentials, transfers or insurer connections.

## Architecture and boundaries

A modular Django monolith owns authorization, validation and writes. PostgreSQL stores relational metadata and a private volume holds immutable PDF originals under generated keys. The API never returns a file path. The Next.js client consumes the same REST contract through a same-origin proxy. Start with Django sessions and CSRF so the browser needs no persistent API token. One shared workspace means every authorized reviewer can see every invoice. Introduce tenant scoping before any multi-organization use.

### Data model

- Phase 1 uses Django User and Group. Patient (synthetic reference, display name) and Provider (name) each have many invoices. Invoice optionally references one of each while incomplete. It has a protected uploader, original file, number, issue date, nonnegative decimal total, currency, timestamps and status. Phase 3 actions now control state changes.
- Phase 2 adds one ExtractionResult per Invoice and an indexed SHA-256 on Invoice. Reliable item suggestions live in JSON with source evidence. Phase 3 stores reviewed rows separately.
- Phase 3 adds append-only AuditLog (many per invoice, actor, timestamp, event and changed fields). Commit events and transitions together.
- Phase 5 adds Payment and Reimbursement (each many per invoice, decimal amount, currency, simulated reference, date and state). Tie reimbursements to payments when matching. Prevent double counting and currency mixing.

## Milestones and acceptance criteria

1. **Backend foundation (verified locally by project owner)** — Compose starts Django and PostgreSQL. A clean migration and repeatable seed produce synthetic records. Anonymous and unassigned users cannot read or write invoices. Staff and Admin can upload, list, inspect and edit metadata. Only Admin manages reference records through Django admin. Invalid PDF envelopes, oversized files, invalid amounts and unsupported states fail without exposing storage details. Automated API tests pass and Swagger describes the endpoints.
2. **Extraction and review (verified by owner on Docker and PostgreSQL, 25 tests passed)** — pypdf handles text fixtures and Tesseract handles scanned fixtures. Flag missing fields, inconsistent item sums and possible duplicates for human correction. Preserve originals and manual edits across retries.
3. **Approval and history (verified by owner with PostgreSQL, 38 passed and zero skipped)** — only Admin can approve reviewed, complete records. Reject invalid transitions and concurrent double approvals. Verify immutable history and locked approved metadata.
4. **Review interface (implemented, full browser verification pending)** — Next.js, React, TypeScript and Tailwind support login, queue, authorized preview and keyboard-friendly correction on desktop and mobile. Verify CSRF and denied preview access.
5. **Financial simulation** — synthetic partial payments and reimbursements reconcile against known balances. Reports separate currencies and flag mismatches. No external financial calls.
6. **Delivery** — Celery and Redis process retries idempotently. GitHub Actions runs migrations, integration and browser tests against clean services. Document Docker deployment, recovery, limitations and a synthetic portfolio walkthrough. Publishing requires separate approval.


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

Verification includes a full state matrix, atomic rollback, concurrent approval, direct database audit writes and a synthetic walkthrough. Run `sh verify-phase2.sh` from the root. See the [README](../README.md) for examples and the legacy Under Review correction path.


## Phase 4 decisions

The Next.js App Router serves a role-aware workspace on port 3000. Browser requests use a same-origin /api/ rewrite. Django owns session cookies, CSRF, role checks, document access and every workflow mutation. Server-side counts and filtering cover all pages. A read-only reference endpoint supports deliberate patient and provider linking. The PDF endpoint streams the authorized original without publishing a storage path.

Run `sh verify-phase4.sh` to exercise the real services. Acceptance includes the backend regression suite with zero skips, frontend lint, strict TypeScript, production build, component tests, and isolated browser flows for Staff and Admin. The browser tests save screenshots on success. See the [dashboard walkthrough](../README.md#open-the-dashboard). No financial simulation is part of Phase 4.
