# MedInvoice · Phase 4

Local portfolio demo for synthetic invoice PDFs only. Never enter real patient details or credentials. No medical billing or privacy compliance claims. No financial transactions or insurer connections.

## Open the dashboard

From the repository root with Docker Desktop running and your existing Phase 3 .env, run:

```sh
docker compose up -d --build --wait
```

Open [MedInvoice](http://127.0.0.1:3000). Use the existing demo_staff password or your Django superuser. For a new checkout, follow the environment and account setup in **Start with Docker Compose** below. To provision missing accounts only, use:

```sh
docker compose exec backend python manage.py seed_demo
docker compose exec backend python manage.py createsuperuser
```

Use `docker compose exec backend python manage.py changepassword demo_staff` if you need a new local password. The demo ships without passwords. Stop the application with `docker compose down` to retain your named volumes.

### Try a review

1. In [Django admin](http://127.0.0.1:8000/admin/) ensure patient SYN-001 and provider Beispiel Klinik exist. Use a separate browser profile if testing two roles simultaneously. Cookies on the same host are shared between ports.
2. Sign in as Staff. Overview shows whole-workspace counts. Select a status card or Invoices to filter and search across all pages. Search matches invoice number, patient reference or provider.
3. Use Upload PDF to drop german.pdf from the synthetic fixture generator below. Choose EUR. In the draft, choose Extract PDF. Expand candidate rows for page excerpts and use **Use** to copy suggestions into the editable form. Check provider and patient links. Exact reference matches select existing records. No records are created from OCR.
4. Compare the original on the left with the values on the right. Use Open PDF if your browser cannot embed PDF files. On narrow screens the document appears above the form. Save draft for partial edits or Confirm review when complete. Use decimal strings such as 1234.56. Acknowledge alerts with an explanation, then Submit for review.
5. Sign in as Admin. Open Under Review and select the invoice. Confirm approval or reject with a reason. Rejected invoices can be reopened. Approved data is read-only. The audit timeline shows the most recent action first.

### Frontend architecture

- frontend/app contains the Next.js App Router layout, session-aware shell and responsive styles. Hash links such as /#invoices/under_review and /#invoice/1 keep navigation in the client. The interface uses Tailwind utilities, shared styles and Lucide icons.
- frontend/components contains the queue, upload form, review workspace and shared states. Local input survives failed actions including 409 responses. Reloading or signing out discards unsaved edits. File upload and extraction show indeterminate progress.
- frontend/lib/api.ts centralizes strict types, request errors, credentials and decimal string formatting. Item sums use integer cents with BigInt. Django revalidates amounts and permissions.
- Next forwards /api/ to Django, preserving trailing slashes. API_ORIGIN is a server build setting, defaulting to http://127.0.0.1:8000 outside Compose. GET /api/session/ issues a CSRF cookie. POST signs in and DELETE signs out. Every write reads the current CSRF cookie for X-CSRFToken. The session cookie stays HttpOnly. A 403 triggers a session check. No token or password is persisted by the UI.
- GET /api/invoices/summary/ aggregates all four states. GET /api/invoices/references/ supplies selectable synthetic records. List parameters are search, status, page and page_size (default 25, maximum 50). GET /api/invoices/{id}/preview/ streams a private, same-origin PDF only to reviewers. See [OpenAPI](http://127.0.0.1:8000/api/schema/) for the complete contract.

### Phase 4 verification

Run `sh verify-phase4.sh` with Docker Compose supporting !reset (2.24.4 or newer recommended), Python 3 and network access for the first image build. It runs the existing strict backend verifier, builds the dashboard, checks lint, TypeScript and frontend tests, and runs Playwright against a separate Compose project with fresh PostgreSQL volumes and no published test ports. It creates phase4_staff and phase4_admin with an ephemeral random password only in that project. Browser tests exercise actual session login, PDF upload, pypdf extraction, Staff restrictions, approval, history, session expiry and invalid files. The script removes only the temporary verification project and its volumes. The regular dashboard stays at http://127.0.0.1:3000.

After successful tests, find the browser captures in .local/screenshots/overview.png and .local/screenshots/review.png. They contain synthetic test records. To run the frontend independently with Node 24 and the Django backend already on port 8000:

```sh
cd frontend
npm install
npm run lint
npm run typecheck
npm test
npm run build
npm run dev
```

### Frontend and full-stack interview practice

- Why refresh the CSRF header after Django signs in a user?
- How can paginated data produce misleading status counts?
- Why should a disabled approval button also have a server-side permission check?
- How does the review form retain edits after a 409 conflict?
- What is the advantage of integer cents for item sums?

## Phase 3 upgrade and verification

Keep your existing .env and Docker volumes. With Docker Desktop running, execute from the project root.

```sh
sh verify-phase2.sh
```

This script verifies the backend through Phase 3. It builds the backend, migrates PostgreSQL, indexes originals, checks OCR languages, runs the full suite and exercises PDF extraction and approval through the in-process REST client. The strict test runner uses Django's actual result and fails for errors, failures, skipped tests or zero tests. No fixed test count. The demo uses temporary synthetic users and files, rolls back database writes and leaves no demo invoice in the queue. For a standalone repeat after rebuilding, run:

```sh
docker compose exec -T backend python manage.py shell < backend/verify_workflow.py
```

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

## Upgrade from Phase 1

From the root, keep the existing .env and volumes. Run the following with Docker Desktop running. Wait for the server and exit the log viewer with Ctrl+C before running the remaining commands.

```sh
docker compose up -d --build
docker compose logs -f backend
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py index_pdfs
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend tesseract --list-langs
docker compose exec backend python manage.py test -v 2
```

Check for deu and eng and zero skipped tests in Docker. The new migration preserves existing records. index_pdfs fills missing hashes for accessible Phase 1 originals and is safe to rerun. New uploads are hashed immediately. Existing accounts continue to work.

## Extraction walkthrough

Generate seven synthetic fixtures in a new directory. To repeat, use a fresh directory name in both commands.

```sh
docker compose exec backend python manage.py demo_pdfs /tmp/phase2
docker compose cp backend:/tmp/phase2 ./phase2
```

1. Log in as demo_staff and open Swagger as below. Upload german.pdf with EUR. Copy its invoice id.
2. POST /api/invoices/{id}/extraction/ with no body. Expect method pypdf, DE-123, 2026-03-15, Beispiel Klinik, SYN-001, EUR, 1234.56 and two item suggestions. Inspect evidence.total for the original page and excerpt.
3. GET the same route for the latest result. Compare with GET /api/invoices/{id}/. The latter remains the manually managed record. PATCH only checked values there, e.g. `{"number":"DE-123","total":"1234.56"}`. Resolve provider_name and patient_reference to actual local provider and patient IDs before assigning relationships. Retry extraction and confirm the edits remain. Raw suggestions are read-only.
4. Upload duplicate.pdf separately and extract. Both results should now flag identical_file and same_provider_number on GET. The latter also catches distinct files when both provider name and number match, ignoring case. Checks compare entered pairs and candidate pairs in the same shared reviewer workspace. Flags prompt review and never reject a submission.
5. Try english.pdf (USD 1234.56), scan.pdf (image-only English, OCR), missing.pdf (null total), ambiguous.pdf (uncertain separator) and malformed.pdf (422). The original Phase 1 seed has no labeled fields. Use the new fixtures for accuracy checks.

## Local extraction design

The detail action inherits Staff and superuser permissions and session CSRF checks. POST or GET returns 403 without reviewer access. GET before a first attempt returns 404. POST returns 200 on completion, 409 for overlapping attempts, 422 for invalid input, 503 for unavailable processing and 504 on timeout. GET returns the stored attempt even after failure. Warnings indicate uncertain fields, errors indicate processing failure and duplicates are computed on read. A completed extraction implies no human approval.

The service in backend/invoices/extraction/service.py claims one result under a PostgreSQL row lock. It releases the transaction before processing. Retries archive the previous successful candidates and evidence before replacing the current attempt. A 90-second lease and conditional final write prevent stale workers overwriting a new run. A future task queue can call run(invoice_id). Only explicit draft edits and human review apply metadata.

The worker uses strict pypdf reading. Pages with fewer than 24 alphanumeric characters trigger Poppler rendering and local Tesseract deu+eng. Documents never leave the local pipeline. Limits are 5 MiB, 8 pages, 32,000 characters per page, 2200 pixels on the longest rendered edge, 6 seconds per render, 10 seconds per OCR call, 40 seconds per worker and 768 MiB virtual memory per Linux worker process. No raw text dumps, filenames or subprocess diagnostics are returned. Authorized results contain short source lines.

The parser supports explicit single-line labels, ISO and German dotted dates, English month names and decimal amounts in EUR, USD and TRY. Conflicting or unrecognized fields remain null. Only explicit Item or Position rows with description | amount are summed. Arbitrary tables, OCR accuracy, noisy scans with substantial embedded text and provider aliases require human review. The worker limits are not a security sandbox. Use only synthetic files.

For native macOS development install local tools with `brew install poppler tesseract tesseract-lang` and reinstall requirements as below. Run `python manage.py demo_pdfs ../phase2` from backend. SQLite skips PostgreSQL locking and trigger tests. Missing PDF or OCR dependencies skip the corresponding integration tests.

## Start with Docker Compose

From the project root on macOS or Linux, start Docker Desktop or Docker Engine with Compose. Python 3 generates two random local values. The script keeps an existing .env intact. If you already copied .env.example manually, fill both blank values first.

```sh
python3 - <<'PY'
from pathlib import Path
import secrets
if not Path(".env").exists():
    text = Path(".env.example").read_text()
    with open(".env", "x") as f:
        f.write(text.replace("KEY=", "KEY="+secrets.token_hex(40))
                .replace("PASSWORD=", "PASSWORD="+secrets.token_hex(24)))
    Path(".env").chmod(0o600)
PY
docker compose config --quiet
docker compose up -d --build
docker compose logs -f backend
```

Wait for migrations and the development server to start, then press Ctrl+C to exit the log viewer. The services stay running.

```sh
docker compose exec backend python manage.py seed_demo
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test -v 2
```

Choose a local password for demo_staff and a different username for your Admin. The seed can be rerun without resetting a password or overwriting edits. To generate a synthetic upload in the project root, run the following once per new filename.

```sh
docker compose exec backend python manage.py seed_demo --noinput --export /tmp/example.pdf
docker compose cp backend:/tmp/example.pdf ./example.pdf
```

Compose uses PostgreSQL 18 on its internal network and private named volumes for database and PDF storage. Django runs migrations at startup. The development server serves admin static assets with --insecure while DEBUG stays off. Use only on localhost. Rebuild after code changes with `docker compose up -d --build`. Stop with `docker compose down` to retain data.

## Try the API

1. Open [login](http://127.0.0.1:8000/api/login/) as demo_staff. Use the same hostname throughout. Django sets a session cookie and redirects to [Swagger UI](http://127.0.0.1:8000/api/docs/). Swagger loads pinned JavaScript and CSS from jsDelivr and supplies the CSRF header for local requests. The [OpenAPI JSON](http://127.0.0.1:8000/api/schema/) works offline.
2. Expand GET /api/invoices/, click **Try it out**, then **Execute**. Find DEMO-001 in results and note its patient and provider IDs.
3. POST /api/invoices/ with example.pdf as document and USD as currency. Omit unused optional fields. Copy the returned id. Draft is the default.
4. GET /api/invoices/{id}/ with that id. PATCH the same id with the JSON below, substituting the IDs printed by the seed command. GET again to verify changes. Use the explicit workflow actions above to change status.
5. Try a negative total, an approved status or a text file. Expect 400. Log out using the form at the top of Swagger, then retry the list to see 403.
6. Sign in at [Django admin](http://127.0.0.1:8000/admin/) as the superuser to manage synthetic patients, providers and users. Assign ordinary reviewers the **Staff** group. Leave their Django staff flag off. The flag alone gives no invoice API rights.

```json
{
  "number": "SYN-002",
  "issue_date": "2026-12-01",
  "patient": 1,
  "provider": 1,
  "total": "125.30",
  "currency": "EUR"
}
```

| Route | Behavior |
| --- | --- |
| GET, POST /api/login/ | HTML session login with CSRF |
| POST /api/logout/ | End session with CSRF |
| GET /api/invoices/?page=1 | Newest first, 25 per page |
| POST /api/invoices/ | Multipart document and currency required, returns 201 |
| GET /api/invoices/{id}/ | Metadata only, missing ID returns 404 |
| PATCH /api/invoices/{id}/ | Partial update, JSON recommended |
| POST /api/invoices/{id}/extraction/ | Run or retry local extraction |
| GET /api/invoices/{id}/extraction/ | Latest suggestions, evidence and flags |
| GET /api/docs/ and /api/schema/ | Public API documentation |

Admin (active superuser) and active Staff group members share all invoices. The server sets uploaded_by. No delete, replacement or download endpoint. Totals use Decimal with up to 10 whole digits and two decimal places. Send decimal strings. USD, EUR and TRY are supported. An empty total is unknown, distinct from zero.

## Native development and offline checks

Run the environment generation step above first. Use Python 3.14 and a dedicated local PostgreSQL database with credentials matching .env. The database user needs permission to create a test database. For a quick smoke test without PostgreSQL, uncomment the USE_SQLITE line. This fallback cannot verify PostgreSQL-specific behavior.

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
cd backend
# export USE_SQLITE=1
python manage.py migrate
python manage.py seed_demo --export ../native-example.pdf
python manage.py createsuperuser
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test -v 2
python manage.py runserver --insecure 127.0.0.1:8000
```

For repeat seeding omit --export. The command refuses to overwrite an existing PDF. Use `python manage.py changepassword demo_staff` to reset the local reviewer's password.

## Code map and limitations

- backend/config contains settings and routes. backend/invoices holds models, migrations, serializer validation, permissions and views, the explicit OpenAPI contract, tests and management commands. Update schema.py alongside API changes.
- Patient and Provider each have zero or more invoices. An invoice can omit either link during entry. Every invoice belongs to one uploader. Protected foreign keys prevent deletion of referenced rows.
- backend/private stores UUID-named originals outside static routes. The 5 MiB check runs after multipart parsing. Extension, declared MIME, header and EOF checks catch common mistakes. They do not prove a PDF is safe or valid. Use trusted synthetic fixtures only. Concurrent edits are last-write-wins.
- frontend is reserved for Phase 4. [The roadmap](docs/ROADMAP.md) covers remaining models, acceptance criteria and Phase 6 GitHub Actions.

## Interview practice

- Why use Decimal and represent totals as JSON strings?
- How does Django's staff flag differ from the Staff group?
- Why does a session-authenticated PATCH need a CSRF token?
- Why can a database rollback leave a PDF behind?
- Which failures could SQLite tests miss on PostgreSQL?


### Extraction interview practice

- Why release the row lock before running OCR?
- How does the lease prevent a late worker overwriting a retry?
- Why check both the file digest and the provider/number pair?
- How would you measure OCR accuracy separately from field parsing?
