from datetime import timedelta
from importlib.util import find_spec
from shutil import which
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from .extraction.parser import money, parse
from .extraction.service import run_worker
from .extraction.worker import read_pages
from .management.commands.demo_pdfs import DE, EN, demo_pdf, scanned
from .models import ExtractionResult, Invoice, Provider
from .tests import upload


def payload(lines):
    return dict(method="pypdf", **parse(["\n".join(lines)]))


class ParserTests(SimpleTestCase):
    def test_fields(self):
        for lines, number, provider, patient, unit in [
            (DE, "DE-123", "Beispiel Klinik", "SYN-001", "EUR"),
            (EN, "EN-456", "Example Clinic A", "SYN-002", "USD"),
        ]:
            data = payload(lines)
            self.assertEqual(data["warnings"], [] if lines == DE else ["items: no reliable item list"])
            fields = data["candidates"]
            for key, expected in dict(number=number, provider_name=provider, patient_reference=patient,
                                      currency=unit, total="1234.56", issue_date="2026-03-15").items():
                self.assertEqual(fields[key], expected)
                self.assertEqual(data["evidence"][key][0]["page"], 1)
        self.assertEqual(payload(DE)["candidates"]["items"][1]["amount"], "234.56")

    def test_money(self):
        for raw in ("1.234,56", "1,234.56", "1234.56", "1 234,56"):
            self.assertEqual(money(raw), "1234.56")
        for raw in ("1.234", "1,23,45", "-1", "0.111", "1e3"):
            self.assertIsNone(money(raw))

    def test_conflicts(self):
        result = payload(["Total: EUR -2", "Currency: USD", "Invoice date: 31.02.2026",
                          "Invoice number: A", "Invoice number: B"])
        self.assertFalse(any(result["candidates"].values()))
        self.assertIn("total: negative amount", result["warnings"])
        self.assertIn("provider_name: missing", result["warnings"])
        self.assertIn("items: sum differs from total", payload(DE[:-1] + ["Total: EUR 1"])["warnings"])

    def test_limits(self):
        for encrypted, count, error in [(True, 1, "encrypted_pdf"), (False, 0, "empty_pdf"),
                                        (False, 9, "page_limit")]:
            reader = SimpleNamespace(is_encrypted=encrypted, pages=[None] * count)
            self.assertEqual(read_pages(reader, b"")["error"], error)

    @patch("invoices.extraction.worker.ocr", return_value="Total: EUR 4.20")
    def test_mixed(self, ocr):
        reader = SimpleNamespace(is_encrypted=False, pages=[
            SimpleNamespace(extract_text=lambda: "\n".join(DE[:3])),
            SimpleNamespace(extract_text=lambda: "")])
        result = read_pages(reader, b"demo")
        ocr.assert_called_once_with(b"demo", 2)
        self.assertEqual(result["method"], "mixed")
        self.assertEqual(result["evidence"]["total"][0]["page"], 2)


@skipUnless(find_spec("pypdf"), "pypdf unavailable")
class WorkerTests(SimpleTestCase):
    def test_digital(self):
        for lines in (EN, DE, EN[:2]):
            self.assertEqual(run_worker(demo_pdf(lines)), payload(lines))

    def test_encrypted_and_empty(self):
        from io import BytesIO
        from pypdf import PdfWriter

        for encrypted in (True, False):
            writer = PdfWriter()
            if encrypted:
                writer.add_blank_page(width=612, height=792)
                writer.encrypt("synthetic-only")
            output = BytesIO()
            writer.write(output)
            expected = "encrypted_pdf" if encrypted else "empty_pdf"
            self.assertEqual(run_worker(output.getvalue())["error"], expected)

    def test_malformed(self):
        self.assertEqual(run_worker(b"%PDF-1.4\nbroken\n%%EOF")["error"], "invalid_or_unsupported_pdf")

    @skipUnless(which("pdftoppm") and which("tesseract"), "OCR binaries unavailable")
    def test_scan(self):
        result = run_worker(scanned())
        self.assertEqual(result["method"], "ocr")
        self.assertEqual(result["candidates"]["total"], "1234.56")


class WorkflowTests(APITestCase):
    def extract(self, url):
        from .extraction.service import execute
        with patch("invoices.extraction.service.publish") as publish, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 202)
        execute(*publish.call_args.args[:2])
        return self.client.get(url)

    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=folder))
        self.staff = get_user_model().objects.create_user("reviewer")
        self.staff.groups.add(Group.objects.get(name="Staff"))
        self.client.force_authenticate(self.staff)
        self.pk = self.create(DE)
        self.detail = f"/api/invoices/{self.pk}/"
        self.url = self.detail + "extraction/"

    def create(self, lines):
        return self.client.post("/api/invoices/", {
            "document": upload(demo_pdf(lines)), "currency": "EUR"}).data["id"]

    def test_denied(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)
        for user in (None, get_user_model().objects.create_user("other")):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.post(self.url).status_code, 403)

    @patch("invoices.extraction.service.run_worker", side_effect=[
        {"error": "timeout"}, {"error": "timeout"}, payload(DE), payload(EN)])
    def test_retry_preserves_review(self, worker):
        self.assertEqual(self.extract(self.url).data["status"], "queued")
        from .extraction.service import execute
        execute(self.pk, str(ExtractionResult.objects.get().job_id))
        self.assertEqual(self.client.get(self.url).data["status"], "failed")
        self.assertEqual(self.extract(self.url).status_code, 200)
        edits = {"number": "MANUAL", "total": "80.00"}
        self.assertEqual(self.client.patch(self.detail, edits).status_code, 200)
        self.assertEqual(self.extract(self.url).data["candidates"]["number"], "EN-456")
        self.assertEqual(ExtractionResult.objects.count(), 1)
        self.assertTrue(edits.items() <= self.client.get(self.detail).data.items())

    @patch("invoices.extraction.service.run_worker", return_value=payload(DE))
    def test_duplicates(self, worker):
        self.create(DE)
        self.assertEqual(self.extract(self.url).data["duplicates"], ["identical_file"])
        other = self.create(EN)
        response = self.extract(f"/api/invoices/{other}/extraction/")
        self.assertEqual(response.data["duplicates"], ["same_provider_number"])
        provider = Provider.objects.create(name="Fake")
        Invoice.objects.all().update(provider=provider, number="same")
        ExtractionResult.objects.filter(invoice_id=other).delete()
        self.assertIn("same_provider_number", self.client.get(self.url).data["duplicates"])

    def test_busy(self):
        ExtractionResult.objects.create(invoice_id=self.pk, status="processing", requested_by=self.staff, expires_at=timezone.now()+timedelta(seconds=90), started_at=timezone.now())
        self.assertEqual(self.client.post(self.url).status_code, 409)
        self.assertEqual(self.client.get(self.url).data["status"], "processing")

    @patch("invoices.extraction.service.run_worker", return_value={"error": "encrypted_pdf"})
    def test_stale_claim_and_safe_error(self, worker):
        from datetime import timedelta

        ExtractionResult.objects.create(invoice_id=self.pk, status="processing", requested_by=self.staff,
                                        started_at=timezone.now() - timedelta(minutes=2))
        response = self.extract(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["error"], "encrypted_pdf")
        self.assertNotIn(Invoice.objects.get().document.name, response.content.decode())

    def test_contract(self):
        schema = self.client.get("/api/schema/").json()
        path = schema["paths"]["/api/invoices/{id}/extraction/"]
        self.assertIn("get", path)
        self.assertIn("409", path["post"]["responses"])




@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL row locking")
class ConcurrentTests(TransactionTestCase):
    def test_second_request_cannot_claim_running_invoice(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        from django.db import connections
        from .extraction.service import Busy, enqueue, execute

        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=folder))
        invoice = Invoice.objects.create(
            uploaded_by=get_user_model().objects.create_user("author"),
            document=upload(demo_pdf(DE)), currency="EUR")
        started, resume = Event(), Event()

        def wait_for_second_request(data):
            started.set()
            resume.wait(10)
            return payload(DE)

        def first_request():
            try:
                job = enqueue(invoice.pk, invoice.uploaded_by)
                execute(invoice.pk, str(job.job_id))
                return ExtractionResult.objects.get(pk=job.pk).status
            finally:
                connections.close_all()

        with patch("invoices.extraction.service.publish"), patch("invoices.extraction.service.run_worker", wait_for_second_request):
            with ThreadPoolExecutor(max_workers=1) as pool:
                first = pool.submit(first_request)
                try:
                    self.assertTrue(started.wait(5))
                    with self.assertRaises(Busy):
                        enqueue(invoice.pk, invoice.uploaded_by)
                finally:
                    resume.set()
                self.assertEqual(first.result(), "succeeded")
        self.assertEqual(ExtractionResult.objects.count(), 1)
