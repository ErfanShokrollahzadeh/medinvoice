# MedInvoice

An independent full-stack portfolio project for reviewing synthetic medical invoices. Upload a PDF, compare suggested values against the original, record a human decision and reconcile simulated expenses. This is a demonstration built for learning, with no client affiliation, real patient records, bank transfers, insurer connections or regulatory compliance claims.

[Demo script](docs/DEMO_SCRIPT.md) · [Interview guide](docs/INTERVIEW_GUIDE.md) · [Workflow reference](docs/WORKFLOWS.md) · [Self-hosting notes](docs/DEPLOYMENT.md) · [Roadmap](docs/ROADMAP.md)

![Dashboard with invoice counts and the synthetic review queue](docs/screenshots/overview.png)

## What the application does

- Reviewers upload private PDFs, search the queue and inspect candidate values with page evidence. German and English labels, grouped monetary formats and image-only pages are supported.
- Celery runs pypdf and local Poppler/Tesseract OCR outside HTTP requests. The UI displays job progress, attempts, errors and retries. A separate process recovers expired work.
- Staff confirm or correct fields and item amounts. Admins approve or reject submissions. Audit history records actors and transitions. Retrying extraction preserves manual edits.
- An append-only simulation tracks partial payments, claims, receipts and corrections. Filtered reports separate currencies, highlight unmatched amounts and export CSV.

## Architecture

The frontend uses Next.js App Router, React, strict TypeScript and Tailwind CSS. The backend uses Python 3.14, Django, Django REST Framework and PostgreSQL. Docker Compose runs the local services. GitHub Actions invokes the same verification script as a local developer. There is no automatic deployment.

```mermaid
flowchart TD
    Browser --> UI[Next.js dashboard]
    UI -->|Session and CSRF| API[Django REST API]
    API --> DB[(PostgreSQL)]
    API --> Files[(Private PDF volume)]
    API -->|After commit| Redis[(Redis broker)]
    Redis --> Worker[Celery worker]
    Worker -->|Read only| Files
    Worker --> Parser[pypdf and local OCR]
    Worker --> DB
    Recovery[Lease recovery] --> DB
    Recovery --> Redis
```

### Database relationships

```mermaid
erDiagram
    USER ||--o{ INVOICE : uploads
    PATIENT o|--o{ INVOICE : identifies
    PROVIDER o|--o{ INVOICE : issues
    INVOICE ||--o| EXTRACTION_RESULT : current
    INVOICE ||--o{ EXTRACTION_SNAPSHOT : archives
    INVOICE ||--o{ INVOICE_ITEM : contains
    INVOICE ||--o{ AUDIT_LOG : records
    INVOICE ||--o{ PAYMENT : settles
    INVOICE ||--o{ REIMBURSEMENT : tracks
    REIMBURSEMENT o|--o{ REIMBURSEMENT : receipts
    USER ||--o{ AUDIT_LOG : performs
    USER o|--o{ EXTRACTION_RESULT : requests
    USER ||--o{ PAYMENT : records
    USER ||--o{ REIMBURSEMENT : records
    PAYMENT o|--o| PAYMENT : reverses
    REIMBURSEMENT o|--o| REIMBURSEMENT : corrects
```

Invoice metadata and reviewed items are independent of extraction evidence. Each new request replaces the current attempt and archives successful prior suggestions. Financial balances are derived from entries. PostgreSQL row locks serialize writes per invoice, and triggers prevent updates or deletes of audit and financial rows.

## Local setup

Use Docker Desktop or Docker Engine with recent Compose v2 supporting `!reset`, Bash and Python 3. Run from the repository root. The first build needs package and image registry access. Existing users should back up the database and document volume before upgrading.

```sh
python3 scripts/init_env.py
docker compose up -d --build --wait
docker compose exec backend python manage.py seed_demo
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py index_pdfs
docker compose ps
```

The initializer creates a private .env only when missing. The web container applies migrations before serving requests. The storage initializer assigns the document volume to container UID 10001, including older originals. The demo seed prompts for a local demo_staff password on first use. Create a different username for the Admin. Existing accounts need no reset. Use `docker compose exec backend python manage.py changepassword demo_staff` if needed.

Open [Dashboard](http://127.0.0.1:3000) · [Admin](http://127.0.0.1:8000/admin/) · [Swagger](http://127.0.0.1:8000/api/docs/) · [OpenAPI](http://127.0.0.1:8000/api/schema/) · [Dependency health](http://127.0.0.1:8000/health/?full=1).

For synthetic samples, use a fresh destination name on subsequent runs. The verifier creates temporary accounts in a different database. To sign in here, use the username and password set by the local seed or superuser command.

```sh
docker compose exec backend python manage.py demo_pdfs /tmp/synthetic
docker compose cp backend:/tmp/synthetic ./synthetic
```

Stop safely with `docker compose down`. Database, Redis and document volumes persist. Restart with `docker compose up -d --wait`. Avoid removing volumes from a working project.

## Review a sample invoice

1. Sign in as demo_staff. Upload german.pdf in EUR and select **Extract PDF**. Try english.pdf for English parsing and scan.pdf for OCR.
2. Inspect the job status and expand candidates for page excerpts. Compare each value to the PDF. Use the existing SYN-001 and Beispiel Klinik records. Select items only when reliable.
3. Confirm the human review, explain any duplicate or validation alerts, then submit. Missing values remain unknown until a reviewer supplies them.
4. Sign in as Admin using a separate browser profile. Approve after checking the record, or reject with a reason. Reopening a rejection returns it to Draft. Approved metadata is locked.
5. Inspect the audit timeline and try the simulated financial operations below.

[Review workspace capture](docs/screenshots/review.png) · [Roles, transitions and API examples](docs/WORKFLOWS.md)

![Live Celery extraction status in the dashboard](docs/screenshots/job.png)

These screenshots come from the Phase 6 synthetic browser run. Headless Chromium left the embedded viewer blank in the review capture. The automated test checks PDF delivery. To check rendering separately, open the German fixture in a desktop browser with inline PDFs enabled and confirm that DE-123 appears inside the left panel. **Open PDF** provides a separate view.

### Background extraction contract

POST `/api/invoices/{id}/extraction/` returns 202 with a job UUID and a Location header. Poll GET on the same route. A fast worker can finish before the first poll. The client backs off from one to eight seconds, stops after 50 checks and offers resume. An active request returns 409. A detected broker publication failure returns 503 and a failed state.

| State | Behavior |
| --- | --- |
| queued | Django commits the request before sending identifiers to Redis. An unclaimed job expires after three minutes. |
| processing | A worker claims the job under a row lock and releases the lock before parsing. A 90-second lease protects against abandoned work. |
| succeeded | Candidates, evidence and warnings are committed with one completion event. No metadata is automatically accepted. |
| failed | The UI shows a safe error code. A reviewer can retry a draft after correcting the cause. |

The recovery service checks every 15 seconds independently of Redis. A transient processing failure or expired processing lease gets at most one retry. An attempt number and UUID prevent stale completions. The queue is not a transactionally guaranteed outbox. A lost publication can require a manual retry after expiry. Check `docker compose logs --tail=50 worker recovery` and the health endpoint. For one manual recovery sweep use `docker compose exec backend python manage.py recover_jobs`.

## Financial simulation

For an approved EUR 1,234.56 invoice, record separate payments of EUR 1,000.00 and EUR 234.56. Open a claim for EUR 1,000.00 with EUR 800.00 expected. Record receipts of EUR 500.00 and EUR 300.00. Use unique references per invoice. The final outstanding balance is **EUR 0.00** and net out-of-pocket cost is **EUR 434.56**. The EUR 200 coverage gap remains visible. See the [ledger rules](docs/WORKFLOWS.md#try-the-synthetic-journey).

![Financial reconciliation with currency-specific totals](docs/screenshots/finance.png)

## Verification

```sh
bash verify-phase6.sh
```

This creates a disposable Compose project with its own environment, PostgreSQL database, Redis broker, private files and random test credentials. It runs migrations, dependency checks, Django tests, lint, strict TypeScript, frontend tests, a Next.js production build, Chromium, live German and English PDF parsing, OCR and an additional retry and approval walkthrough. The live checks require a responsive non-eager Celery worker. Only verification volumes are deleted. A missing suite, skip, failure or flaky browser test fails verification. Inspect `artifacts/medinvoice-check-*/` for reports and screenshots. CI retains these for seven days.

For focused checks on the running local stack:

```sh
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test -v 2 --testrunner=invoices.verification.VerificationRunner
docker compose exec frontend npm run lint
docker compose exec frontend npm run typecheck -- --incremental false
docker compose run --rm --no-deps --user root frontend npm test
docker compose build frontend
```

The Phase 6 local Docker run passed 55 backend, 7 frontend and 2 browser tests with zero failures or skips. The live worker processed German and English digital PDFs and a scan, then verified retry, manual edits and approval. The hosted full-stack job passed at `0dd3012`. Rerun the suite after changing dependencies or CI actions.

### Dependency review

Use a separate Python environment with pip-audit installed and registry access. The lockfiles pin application dependencies. OS packages and tagged images can change.

```sh
pip-audit -r backend/requirements.lock --no-deps --disable-pip
(cd frontend && npm audit)
```

The frontend lockfile resolves Next.js 16.5.3. The backend pins Django 6.0.11, Django REST framework 3.18.3, pypdf 7.4.2, Pillow 13.0.0 and sqlparse 0.6.1. Run both audits and the full verification suite after dependency changes. The results above predate this dependency refresh.

[Pillow advisory GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) affects 13.0.0. MedInvoice uses Pillow to draw synthetic test fixtures and does not use ImageMath. Keep the advisory visible in audit results and update when a patched release is available.

## Security and limitations

- Only synthetic records belong here. All authorized reviewers share one workspace. A trusted Admin can both review and approve. No tenant isolation or separation of duties is claimed.
- Django owns the HttpOnly session and session-based CSRF checks. API writes use the CSRF cookie. No credentials are stored in browser localStorage. The backend checks roles independently of navigation.
- Originals use UUID filenames and a private same-origin preview. The worker mounts them read-only. PDF envelope checks, 5 MiB files, eight pages, 2,200-pixel rendering, a 40-second subprocess deadline and a 60-second task limit reduce exposure. These controls are not malware scanning or a complete sandbox.
- Logs allowlist basic event metadata. Keep reasons and notes synthetic. Reports use Decimal, require authorization and quote CSV text. The demo loads matching invoices in memory.
- Local Compose is for development. Review [deployment and recovery](docs/DEPLOYMENT.md) before any hosting decision. This project makes no healthcare, billing or privacy compliance claims.
- Next improvements include dependency scanning against current advisories, tested restore drills, queue metrics, stronger parser isolation, and a larger labeled OCR evaluation set.
