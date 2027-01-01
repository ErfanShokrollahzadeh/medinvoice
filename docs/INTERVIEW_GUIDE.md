# MedInvoice interview guide

Describe this as an independent portfolio demonstration with synthetic fixtures. Distinguish checks performed on your own machine from tests added for later execution.

## Django, PostgreSQL and REST

**Why a Django monolith?** The review, finance and audit operations share one transactional database. A separate worker handles expensive parsing while reusing the same application code.

**Where is authorization enforced?** IsReviewer delegates to the active superuser or Staff group check. The approval and finance handlers separately enforce Admin rights. Hiding a button is only a usability feature.

**How do two simultaneous approvals behave?** The view locks the invoice with select_for_update inside transaction.atomic. The second request reads the committed state after waiting and receives 409. The first decision and audit event commit together.

**Why keep status out of PATCH?** Dedicated actions in workflow.py validate the current state, reviewer confirmation, required fields and warning acknowledgement. Generic edits invalidate earlier review.

**Why is SQLite insufficient?** It cannot exercise PostgreSQL row locks or the trigger functions guarding audit and financial tables. The strict runner fails on these skipped checks.

**Why 202 instead of 200?** The request commits a job. The client follows the Location to observe processing or failure. A 409 prevents overlapping work and 503 signals a publication failure.

## Celery, Redis and reliability

**Why transaction.on_commit?** A worker can start before its request finishes. Publication after commit prevents it from reading uncommitted state. A rollback publishes nothing.

**What if Redis disappears?** A detected dispatch failure closes the queued record with a safe code. A lost message leaves a queued lease, which recovery expires. A transactional outbox would improve delivery guarantees.

**Is delivery exactly once?** No. A late acknowledgement allows redelivery. The invoice lock, current job UUID, state and attempt number ensure a single terminal write. OCR may execute more than once after a crash.

**Why a separate recovery service?** A scheduled task delivered by the same unavailable broker cannot recover that broker's lost work. The recovery command checks PostgreSQL independently.

**What prevents stuck OCR?** The parser runs in a process group with a deadline. Rendering and Tesseract have shorter limits. Celery has a hard limit and abandoned leases become retryable or terminal.

**How are manual edits protected?** Extraction writes candidates and evidence to ExtractionResult. Successful prior suggestions are archived before retry. Confirmed fields live on Invoice and InvoiceItem.

## Financial reasoning

**Why are duplicate references insufficient?** Two different references could both spend the last available balance. The invoice lock protects the calculation and insert together. References handle replay of the same request.

**What does out of pocket mean here?** Net payments minus net receipts. The EUR example is 1234.56 minus 800.00, giving 434.56. Expected coverage is not cash received.

**How do reports avoid inconsistent totals?** Read-only PostgreSQL snapshots keep payment and claim queries consistent. Decimal and integer cents preserve precision, and totals never combine currencies.

## React, Next.js and sessions

**What does the Next.js rewrite do?** It forwards same-origin API requests to Django. The browser manages the HttpOnly session cookie. The typed client reads the current CSRF cookie for each write because login rotates it.

**Why poll instead of opening a WebSocket?** Jobs have bounded lifetimes. A capped timeout loop makes fewer requests over time, stops after a limit and cleans up on navigation. The form stays separate from refreshed candidate data.

**How do you test the UI against reality?** Component tests cover money, display states and error handling. Playwright signs into a disposable stack, uploads a real fixture, confirms candidates, switches roles, reconciles payments and checks access after logout.

## Docker and CI

**Why share a volume?** The worker receives only identifiers. It uses a read-only mount for originals. A multi-host installation would need consistent private object storage.

**How is CI isolated?** verify-phase6.sh creates a unique Compose project, a private environment, ephemeral users and new volumes. The exit trap targets only that test project.

**What blocks a release?** Failed, skipped, flaky or missing required checks fail the verifier. The workflow stores reports and screenshots. It does not publish images or deploy. A deployment review still needs restore tests, monitoring and access controls.
