# MedInvoice · 2 minute 45 second walkthrough

Before presenting, follow the README setup. Open the dashboard as Staff and a separate browser profile as Admin. Prepare german.pdf, an existing approved EUR example if OCR is slow, and the financial references below. Check worker health. Use only synthetic fixtures.

### 0:00–0:20 · The problem

“This is my independent portfolio project. I wanted to show how to automate repetitive invoice entry while keeping decisions with a human. The data and financial activity are synthetic.”

Show status counts and search by provider. Open Upload PDF.

### 0:20–0:55 · Background processing

Upload german.pdf in EUR. Click Extract PDF. Point to the job identifier and attempts. If it completes immediately, explain that the worker finished between polls. Expand the total evidence.

“Django commits a job before sending its identifiers to Redis. Celery extracts text using pypdf and uses local OCR for pages with too little text. The German amount 1.234,56 becomes 1234.56.”

### 0:55–1:25 · Human review

Use the number, issue date, currency, total, provider, patient reference and items. Check the two line amounts against the PDF. Confirm review, acknowledge any duplicate with a synthetic explanation, and submit. Show the Staff view awaiting a decision.

### 1:25–1:50 · Approval

Switch to the Admin profile, refresh Under Review, open the invoice and approve. Show its read-only fields and the audit timeline.

“PostgreSQL locks the invoice during a decision. A repeated approval cannot create a second approval event.”

### 1:50–2:30 · Reconciliation

In Simulated finances enter PAY-A for 1000.00 and PAY-B for 234.56. Open CLAIM-A for 1000.00 with 800.00 expected. Record RCPT-A for 500.00 and RCPT-B for 300.00. Use the current date. If time is short, show the prepared example and identify it as such.

Show EUR 0.00 outstanding, EUR 434.56 out of pocket and the EUR 200.00 coverage gap. Open Reconciliation and show the currency filter and CSV export.

### 2:30–2:45 · Engineering trade-offs

“Corrections append entries. The worker can retry without applying changes to reviewed metadata. I use a disposable stack to test the whole journey. The next reliability improvements would be a transactional outbox and monitored restore drills.”

Only describe verification results you have actually run. This is a demonstration and makes no compliance claim.
