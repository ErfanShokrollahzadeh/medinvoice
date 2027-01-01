from io import StringIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError
from rest_framework.test import APIClient, APITestCase

from .management.commands.seed_demo import demo_pdf
from .models import Invoice
from .serializers import MAX_SIZE


def upload(data=None, name="invoice.pdf", mime="application/pdf"):
    return SimpleUploadedFile(name, demo_pdf() if data is None else data, mime)


class InvoiceTests(APITestCase):
    url = "/api/invoices/"

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=folder.name))
        call_command("seed_demo", noinput=True, stdout=StringIO())
        self.invoice = Invoice.objects.get()
        self.staff = self.invoice.uploaded_by
        self.detail = f"{self.url}{self.invoice.pk}/"
        self.client.force_authenticate(self.staff)

    def test_repeat_seed(self):
        call_command("seed_demo", noinput=True, stdout=StringIO())
        self.assertEqual(Invoice.objects.count(), 1)

    def test_denied(self):
        outsider = get_user_model().objects.create_user("outsider", is_staff=True)
        for user in (None, outsider):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.get(self.detail).status_code, 403)
            self.assertEqual(self.client.post(self.url, {}).status_code, 403)
            self.assertEqual(self.client.patch(self.detail, {"number": "bad"}).status_code, 403)

    def test_admin(self):
        admin = get_user_model().objects.create_superuser("admin")
        self.client.force_authenticate(admin)
        self.assertEqual(self.client.patch(self.detail, {"number": "A"}).status_code, 200)
        self.assertEqual(self.client.get(self.url).data["count"], 1)

    def test_session_csrf_logout(self):
        client = APIClient(enforce_csrf_checks=True)
        self.staff.set_password("test-only")
        self.staff.save()
        client.get("/api/login/")
        response = client.post("/api/login/", {"username": "demo_staff", "password": "test-only"},
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertRedirects(response, "/api/docs/")
        self.assertEqual(client.patch(self.detail, {"number": "B"}).status_code, 403)
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.patch(self.detail, {"number": "B"}, format="json",
                                      HTTP_X_CSRFTOKEN=token).status_code, 200)
        client.post("/api/logout/", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(client.get(self.url).status_code, 403)

    def test_create_and_edit(self):
        response = self.client.post(self.url, {"document": upload(), "currency": "TRY"})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], "draft")
        self.assertEqual(response.data["uploaded_by"], self.staff.pk)
        self.assertNotIn("document", response.data)
        item = Invoice.objects.get(pk=response.data["id"])
        self.assertNotIn("invoice.pdf", item.document.name)
        with item.document.open() as original:
            self.assertEqual(original.read(), demo_pdf())
        self.assertEqual(self.client.get("/media/" + item.document.name).status_code, 404)
        url = f"{self.url}{item.pk}/"
        changes = {"number": "T-1", "total": "15.90", "issue_date": "2026-01-01",
                   "patient": self.invoice.patient_id, "provider": self.invoice.provider_id}
        self.assertEqual(self.client.patch(url, changes, format="json").status_code, 200)
        self.assertEqual(self.client.get(url).data["total"], "15.90")
        self.assertEqual(self.client.post(url + "review/", {"confirm": True}, format="json").status_code, 200)
        self.assertEqual(self.client.post(url + "submit/").status_code, 200)
        self.assertEqual(self.client.get(self.url).data["results"][0]["status"], "under_review")
        self.assertEqual(self.client.patch(url, {"status": "draft"}).status_code, 409)
        self.assertEqual(self.client.delete(url).status_code, 405)

    def test_invalid_uploads(self):
        for file in [upload(b""), upload(b"fake"), upload(b"%PDF-1.4\ntruncated"),
                     upload(name="demo.exe"), upload(mime="text/plain"),
                     upload(b"%PDF-1.4\n" + b"x" * MAX_SIZE + b"%%EOF")]:
            with self.subTest(size=file.size, name=file.name):
                self.assertEqual(self.client.post(self.url, {"document": file, "currency": "USD"}).status_code, 400)
        self.assertEqual(self.client.post(self.url, {"document": upload()}).status_code, 400)
        self.assertEqual(self.client.post(self.url, {"currency": "USD"}).status_code, 400)
        self.assertEqual(Invoice.objects.count(), 1)

    def test_invalid_edits(self):
        for data in [{"status": "approved"}, {"total": "-1"}, {"total": "1.001"},
                     {"currency": "XYZ"}, {"patient": -1}, {"uploaded_by": 2},
                     {"document": upload()}, {"issue_date": "2026-02-31"}, {"typo": "x"}]:
            self.assertEqual(self.client.patch(self.detail, data).status_code, 400, data)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, "draft")

    def test_failed_insert_removes_file(self):
        with patch.object(Invoice, "_do_insert", side_effect=IntegrityError("private details")):
            response = self.client.post(self.url, {"currency": "EUR", "document": upload()})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(b"private details", response.content)
        self.assertEqual(len(self.invoice.document.storage.listdir("invoices")[1]), 1)

    def test_schema(self):
        paths = self.client.get("/api/schema/").json()["paths"]
        self.assertIn("post", paths[self.url])
        self.assertIn("patch", paths[self.url + "{id}/"])
