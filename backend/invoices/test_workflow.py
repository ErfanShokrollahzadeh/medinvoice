from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import DatabaseError, connection, connections, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from .models import AuditLog, ExtractionSnapshot, Invoice, Patient, Provider
from .test_extraction import DE, payload
from .tests import upload


class Setup:
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=folder))
        self.admin = get_user_model().objects.create_superuser("admin")
        self.staff = get_user_model().objects.create_user("staff")
        self.staff.groups.add(Group.objects.get_or_create(name="Staff")[0])
        self.client = APIClient()
        self.client.force_authenticate(self.staff)
        response = self.client.post("/api/invoices/", {"document": upload(), "currency": "EUR"})
        self.invoice = Invoice.objects.get(pk=response.data["id"])
        self.url = f"/api/invoices/{self.invoice.pk}/"
        self.data = dict(number="D-10", issue_date="2026-01-01", total="10.00",
                         provider=Provider.objects.create(name="Synthetic Provider").pk,
                         patient=Patient.objects.create(reference="SYN-9", display_name="Test").pk,
                         confirm=True)

    def post(self, action, data=None, status=200):
        if action == "extraction" and status == 200:
            from .extraction.service import execute
            with patch("invoices.extraction.service.publish"), self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.url + action + "/")
                self.assertEqual(response.status_code, 202)
            execute(self.invoice.pk, response.data["job_id"])
            response = self.client.get(self.url + action + "/")
        else:
            response = self.client.post(self.url + action + "/", data or {}, format="json")
        self.assertEqual(response.status_code, status, response.data)
        return response.data

    def submit(self):
        self.post("review", self.data)
        self.post("submit")


class WorkflowTests(Setup, APITestCase):
    def test_matrix(self):
        self.client.force_authenticate(self.admin)
        self.post("review", self.data)
        for state, allowed in {"draft": {"submit"}, "under_review": {"approve", "reject"},
                               "approved": set(), "rejected": {"reopen"}}.items():
            for action in ("submit", "approve", "reject", "reopen"):
                with self.subTest(state=state, action=action):
                    Invoice.objects.filter(pk=self.invoice.pk).update(status=state, reviewed=True)
                    self.post(action, {"reason": "Correction needed"}, 200 if action in allowed else 409)

    def test_staff_rejection_and_reopen(self):
        self.submit()
        self.post("approve", status=403)
        self.post("reject", {"reason": "Error"}, 403)
        self.client.force_authenticate(self.admin)
        self.post("reject", {"reason": " "}, 400)
        self.post("reject", {"reason": "Wrong amount"})
        self.assertEqual(self.invoice.history.last().reason, "Wrong amount")
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.patch(self.url, {"number": "X"}).status_code, 409)
        self.assertFalse(self.post("reopen")["reviewed"])
        self.post("submit", status=400)
        self.assertEqual(self.client.patch(self.url, {"number": "X"}).status_code, 200)

    def test_unauthorized(self):
        for user in (None, get_user_model().objects.create_user("outsider", is_staff=True)):
            self.client.force_authenticate(user)
            for name in ("approve", "submit", "reject", "reopen", "acknowledge", "review"):
                self.post(name, status=403)
            for name in ("audit", "review"):
                self.assertEqual(self.client.get(self.url + name + "/").status_code, 403)

    def test_cannot_bypass(self):
        for status in Invoice.Status.values:
            self.assertEqual(self.client.patch(self.url, {"status": status}).status_code, 400)
            self.assertEqual(self.client.post("/api/invoices/", dict(status=status, currency="EUR",
                                                                     document=upload())).status_code, 400)
        self.post("review", self.data)
        self.client.patch(self.url, {"number": "D-11"})
        self.post("submit", status=400)

    def test_required_fields(self):
        self.post("review", {}, 400)
        for field in self.data:
            with self.subTest(field=field):
                self.post("review", {k: v for k, v in self.data.items() if k != field}, 400)
        self.post("review", {**self.data, "total": "0"}, 400)
        self.submit()
        self.client.force_authenticate(self.admin)
        for field, value in dict(number="", patient=None, provider=None, issue_date=None,
                                 total=0, currency="").items():
            with self.subTest(field=field):
                with transaction.atomic():
                    if field == "currency":
                        self.assertEqual(self.client.patch(self.url, {"currency": ""}).status_code, 409)
                    else:
                        Invoice.objects.filter(pk=self.invoice.pk).update(**{field: value})
                        self.post("approve", status=400)
                    transaction.set_rollback(True)

    def test_schema_and_edit_log(self):
        paths = self.client.get("/api/schema/").json()["paths"]
        for name in ("review", "acknowledge", "submit", "approve", "reject", "reopen", "audit"):
            self.assertIn("/api/invoices/{id}/" + name + "/", paths)
        self.client.patch(self.url, {"number": "SYN-EDIT"})
        event = self.invoice.history.last()
        self.assertEqual(event.action, "edit")
        self.assertEqual(event.changed_fields, ["number"])
        self.assertEqual(event.actor_id, self.staff.pk)

    def test_items(self):
        for items in [[{"amount": "10.00"}], [{"description": "A", "amount": "-1"}],
                      [{"description": "A", "amount": "9.99"}]]:
            self.post("review", {**self.data, "items": items}, 400)
        items = [{"description": "A", "amount": "9.90"}, {"description": "B", "amount": "0.10"}]
        self.assertEqual(self.post("review", {**self.data, "items": items})["invoice"]["items"], items)
        self.assertEqual(self.client.patch(self.url, {"total": "9.00"}).status_code, 400)
        self.assertEqual(self.client.patch(self.url, {"items": []}, format="json").data["items"], [])

    @patch("invoices.extraction.service.run_worker", return_value=payload(DE))
    def test_review_and_audit(self, worker):
        self.post("extraction")
        self.post("extraction")
        self.assertTrue(ExtractionSnapshot.objects.get().evidence)
        reviewed = self.post("review", {"confirm": True, "accept": ["items", "currency", "total", "issue_date"],
                                        "number": "CORRECTED", "patient": self.data["patient"],
                                        "provider": self.data["provider"]})
        self.assertEqual(reviewed["invoice"]["total"], "1234.56")
        self.assertEqual(self.invoice.extraction.candidates["number"], "DE-123")
        self.post("submit")
        self.client.force_authenticate(self.admin)
        self.post("approve")
        self.post("approve", status=409)
        self.post("extraction", status=409)
        self.post("review", self.data, 409)
        self.assertEqual(self.client.patch(self.url, {"total": "4.00"}).status_code, 409)
        history = self.client.get(self.url + "audit/").data
        self.assertEqual([h["action"] for h in history], ["create", "extraction_started",
                         "extraction_completed", "extraction_started", "extraction_completed",
                         "review", "submit", "approve"])
        self.assertEqual(history[-1]["actor"], self.admin.pk)
        self.assertEqual(history[-1]["previous_state"], "under_review")
        self.assertNotIn("Rechnungsnummer", str(history))
        self.assertEqual(worker.call_count, 2)

    @patch("invoices.extraction.service.run_worker", return_value=payload(DE[:2]))
    def test_warnings_and_new_duplicates(self, worker):
        self.post("extraction")
        warnings = self.post("review", self.data)["warnings"]
        self.assertTrue(warnings)
        self.post("acknowledge", {"warnings": warnings}, 400)
        self.post("acknowledge", {"warnings": warnings, "reason": "Checked original"})
        self.post("submit")
        self.client.post("/api/invoices/", {"document": upload(), "currency": "EUR"})
        self.client.force_authenticate(self.admin)
        self.assertIn("identical_file", self.post("approve", status=400)["warnings"])
        current = self.client.get(self.url + "review/").data["warnings"]
        self.post("acknowledge", {"warnings": current, "reason": "Synthetic repeat"})
        self.post("approve")

    def test_append_only(self):
        event = AuditLog.objects.get()
        for operation in (event.delete, event.save, AuditLog.objects.all().delete,
                          lambda: AuditLog.objects.update(reason="changed")):
            with self.assertRaises(ValueError):
                operation()
        self.post("audit", status=405)
        self.assertEqual(self.client.delete(self.url + "audit/").status_code, 405)

    def test_rollback(self):
        self.submit()
        self.client.force_authenticate(self.admin)
        with patch("invoices.workflow.record", side_effect=DatabaseError), self.assertRaises(DatabaseError):
            self.post("approve")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, "under_review")


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL")
class PostgresTests(Setup, TransactionTestCase):
    def test_database_guard(self):
        for query in ["DELETE FROM invoices_auditlog", "UPDATE invoices_auditlog SET reason='x'"]:
            with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(query)

    def test_concurrent_approval(self):
        self.submit()
        barrier = Barrier(2)

        def approve(_):
            try:
                client = APIClient()
                client.force_authenticate(self.admin)
                barrier.wait(timeout=10)
                return client.post(self.url + "approve/").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(approve, range(2))), [200, 409])
        self.assertEqual(self.invoice.history.filter(action="approve").count(), 1)
