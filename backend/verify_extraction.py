"""Run through manage.py shell. Roll back synthetic records and isolate PDFs."""
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.test import override_settings
from rest_framework.test import APIClient

from invoices.management.commands.demo_pdfs import DE, EN, demo_pdf, scanned

print("Database:", connection.vendor)
failures = []
with TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), transaction.atomic():
    user = get_user_model().objects.create_user("verify_phase2_" + folder.split("/")[-1])
    user.groups.add(Group.objects.get(name="Staff"))
    client = APIClient(HTTP_HOST="localhost")
    client.force_authenticate(user)
    for name, pdf, currency, method, number in [
        ("german", demo_pdf(DE), "EUR", "pypdf", "DE-123"),
        ("english", demo_pdf(EN), "USD", "pypdf", "EN-456"),
        ("scan", scanned(), "USD", "ocr", "EN-456"),
    ]:
        file = SimpleUploadedFile(name + ".pdf", pdf, "application/pdf")
        upload = client.post("/api/invoices/", {"document": file, "currency": currency})
        print(name, "upload", upload.status_code)
        if upload.status_code != 201:
            failures.append(name)
            continue
        url = f"/api/invoices/{upload.data['id']}/extraction/"
        run = client.post(url)
        read = client.get(url)
        print(name, "POST", run.status_code, "GET", read.status_code,
              run.data.get("error") or run.data.get("method"))
        expected = {"number": number, "currency": currency, "total": "1234.56",
                    "issue_date": "2026-03-15"}
        if not (run.status_code == read.status_code == 200 and
                read.data["status"] == "completed" and read.data["method"] == method and
                expected.items() <= read.data["candidates"].items() and
                read.data["evidence"]["total"][0]["page"] == 1):
            failures.append(name)
    transaction.set_rollback(True)
if failures:
    raise SystemExit("Extraction verification failed for " + ", ".join(failures))
