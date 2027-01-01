"""End-to-end synthetic review through DRF. Roll back database and storage changes."""
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import override_settings
from rest_framework.test import APIClient

from invoices.management.commands.demo_pdfs import DE, demo_pdf
from invoices.models import Patient, Provider


def checked(response, code=200):
    if response.status_code != code:
        raise SystemExit(f"Workflow demo stopped at HTTP {response.status_code}")
    return response.data


with TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), transaction.atomic():
    staff = get_user_model().objects.create_user("staff_" + uuid4().hex)
    staff.groups.add(Group.objects.get(name="Staff"))
    admin = get_user_model().objects.create_superuser("admin_" + uuid4().hex)
    patient, _ = Patient.objects.get_or_create(reference="SYN-001", defaults={"display_name": "Test"})
    provider, _ = Provider.objects.get_or_create(name="Beispiel Klinik")
    client = APIClient(HTTP_HOST="localhost")
    client.force_authenticate(staff)
    file = SimpleUploadedFile("demo.pdf", demo_pdf(DE), "application/pdf")
    invoice = checked(client.post("/api/invoices/", {"document": file, "currency": "EUR"}), 201)
    base = f"/api/invoices/{invoice['id']}/"

    def post(action, **data):
        return checked(client.post(base + action + "/", data, format="json"))

    post("extraction")
    review = post("review", confirm=True, patient=patient.pk, provider=provider.pk,
                  accept=["number", "issue_date", "total", "currency", "items"])
    if review["warnings"]:
        post("acknowledge", warnings=review["warnings"], reason="Verified isolated demo repeat")
    post("submit")
    client.force_authenticate(admin)
    approved = post("approve")
    events = [row["action"] for row in checked(client.get(base + "audit/"))]
    print("Synthetic demo:", approved["status"], approved["total"], events)
    if (approved["status"] != "approved" or approved["total"] != "1234.56"
            or len(approved["items"]) != 2 or events[-2:] != ["submit", "approve"]):
        raise SystemExit("Unexpected workflow result")
    transaction.set_rollback(True)
