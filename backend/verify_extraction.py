"""Live integration checks. Run only inside the disposable verification project."""
import os
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from rest_framework.test import APIClient

from config.celery import app
from invoices.management.commands.demo_pdfs import DE, EN, demo_pdf, scanned

if not settings.LOCAL_DEMO or os.getenv("VERIFICATION_STACK") != "1":
    raise SystemExit("Use verify-phase6.sh in a disposable project.")
if connection.vendor != "postgresql" or app.conf.task_always_eager or not app.control.ping(timeout=2):
    raise SystemExit("PostgreSQL and a live non-eager Celery worker are required.")

client = APIClient(HTTP_HOST="localhost")
client.force_authenticate(get_user_model().objects.get(username="phase4_staff"))


def wait_for_job(url):
    queued = client.post(url)
    if queued.status_code != 202:
        raise SystemExit(f"Unexpected enqueue HTTP {queued.status_code}")
    deadline = time.monotonic() + 130
    while time.monotonic() < deadline:
        read = client.get(url)
        if read.status_code != 200 or read.data["job_id"] != queued.data["job_id"]:
            raise SystemExit("Job identity or status endpoint failed")
        if read.data["status"] == "succeeded" and read.data["attempts"] > 0:
            return read.data
        if read.data["status"] == "failed":
            raise SystemExit("Worker failed: " + read.data["error"])
        time.sleep(0.5)
    raise SystemExit("Worker did not finish in time")


for name, pdf, currency, method, number in [
    ("german", demo_pdf(DE), "EUR", "pypdf", "DE-123"),
    ("english", demo_pdf(EN), "USD", "pypdf", "EN-456"),
    ("scan", scanned(), "USD", "ocr", "EN-456"),
]:
    file = SimpleUploadedFile(name + ".pdf", pdf, "application/pdf")
    upload = client.post("/api/invoices/", {"document": file, "currency": currency})
    if upload.status_code != 201:
        raise SystemExit("Upload failed")
    base = f"/api/invoices/{upload.data['id']}/"
    result = wait_for_job(base + "extraction/")
    expected = {"number": number, "currency": currency, "total": "1234.56", "issue_date": "2026-03-15"}
    if (result["method"] != method or not expected.items() <= result["candidates"].items()
            or result["evidence"]["total"][0]["page"] != 1):
        raise SystemExit(f"Unexpected {name} candidates")
    print(name, method, "succeeded", result["attempts"])
