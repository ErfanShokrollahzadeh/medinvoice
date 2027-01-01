import csv
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections, DatabaseError, transaction
from django.test import TransactionTestCase
from rest_framework.test import APITestCase, APIClient

from .models import Invoice, Payment, Reimbursement
from .test_workflow import Setup


class Approved(Setup):
    def setUp(self):
        super().setUp()
        self.data["total"] = "1234.56"
        self.submit()
        self.client.force_authenticate(self.admin)
        self.post("approve")
        self.index = 0

    def entry(self, kind, amount=None, status=201, **kwargs):
        self.index += 1
        body = dict(kind=kind, reference=f"test-{self.index}", date="2026-06-01",
                    notes="Demo correction", currency="EUR")
        if amount is not None:
            body["amount"] = amount
        return self.post("finance", {**body, **kwargs}, status)

    def claim(self):
        self.entry("payment", "1000.00")
        return self.entry("claim", "900.00", expected="800.00")["summary"]["claim_id"]


class FinanceTests(Approved, APITestCase):
    def test_journey(self):
        first = self.entry("payment", "1000.00")["summary"]
        self.assertEqual((first["outstanding"], first["payment_status"]), ("234.56", "partially_paid"))
        self.assertEqual(self.entry("payment", "234.56")["summary"]["payment_status"], "paid")
        claim = self.entry("claim", "1000", expected="800")["summary"]["claim_id"]
        first = self.entry("receipt", "500", target=claim)["summary"]
        self.assertEqual(first["claim_status"], "partially_reimbursed")
        last = self.entry("receipt", "300", target=claim)["summary"]
        self.assertEqual((last["received"], last["due"], last["outstanding"], last["out_of_pocket"]),
                         ("800.00", "0.00", "0.00", "434.56"))
        self.assertEqual(last["claim_status"], "reimbursed")
        self.assertEqual(last["flags"], ["coverage_gap"])
        self.assertEqual(self.invoice.history.filter(action__startswith="finance_").count(), 5)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, "approved")

    def test_rules(self):
        for amount in (0.1, "-1", "0", "1.001", "NaN", "1234.57"):
            self.entry("payment", amount, 400)
        self.entry("payment", "1", 400, currency="USD")
        self.entry("claim", "1", 400, expected="1")
        self.entry("payment", "100", reference="REF")
        self.entry("payment", "100", 409, reference="ref")
        self.entry("claim", "50", 400, expected="51")
        self.entry("claim", "100", 409, expected="100", reference="REF")
        claim = self.entry("claim", "100", expected="50")["summary"]["claim_id"]
        self.entry("receipt", "51", 400, target=claim)
        self.entry("receipt", "1", 409, target=claim+1)
        self.entry("claim", "1", 409, expected="1")
        self.assertEqual(Payment.objects.count(), 1)

    def test_corrections(self):
        claim = self.claim()
        payment = Payment.objects.get().pk
        receipt = self.entry("receipt", "500", target=claim)["history"][-1]["id"]
        self.entry("reverse_payment", target=payment, status=409)
        self.entry("reject", target=claim, status=409)
        self.entry("reverse", target=receipt, status=400, notes=" ")
        self.entry("reverse", target=receipt)
        self.entry("reverse", target=receipt, status=409)
        self.assertEqual(self.entry("reject", target=claim)["summary"]["claim_status"], "rejected")
        self.assertEqual(self.entry("reverse_payment", target=payment)["summary"]["paid"], "0.00")
        self.entry("reverse_payment", target=payment, status=409)
        self.assertEqual(Payment.objects.count(), 2)
        self.assertEqual(Reimbursement.objects.count(), 4)

    def test_immutable_and_atomic(self):
        with patch("invoices.finance.record", side_effect=DatabaseError), self.assertRaises(DatabaseError):
            self.entry("payment", "10")
        self.assertFalse(Payment.objects.exists())
        self.claim()
        for model in (Payment, Reimbursement):
            obj = model.objects.first()
            for method in (obj.delete, obj.save, model.objects.all().delete,
                           lambda: model.objects.update(amount="1")):
                with self.assertRaises(ValueError):
                    method()
        self.assertEqual(self.client.delete(self.url+"finance/").status_code, 405)

    def test_void_and_replace(self):
        claim = self.claim()
        self.entry("void", target=claim)
        new = self.entry("claim", "900", expected="900")["summary"]
        self.assertNotEqual(claim, new["claim_id"])
        self.entry("receipt", "100", target=claim, status=409)
        self.entry("receipt", "900", target=new["claim_id"])
        self.entry("receipt", "0.01", target=new["claim_id"], status=400)
        self.assertEqual(self.client.get("/api/invoices/reports/?status=bad").status_code, 400)

    def test_permissions(self):
        self.client.force_authenticate(self.staff)
        self.entry("payment", "1", 403)
        self.assertEqual(self.client.get(self.url+"finance/").status_code, 200)
        self.assertEqual(self.client.get("/api/invoices/reports/?export=csv").status_code, 200)
        self.client.force_authenticate(None)
        for path in (self.url+"finance/", "/api/invoices/reports/?export=csv"):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.client.force_authenticate(self.admin)
        Invoice.objects.update(status="draft")
        self.entry("payment", "1", 409)

    def test_report(self):
        self.claim()
        self.invoice.refresh_from_db()
        self.invoice.pk = None
        self.invoice.currency = "USD"
        self.invoice.number = "=1+2"
        self.invoice.save()
        path = "/api/invoices/reports/"
        totals = self.client.get(path).data["totals"]
        self.assertEqual(totals["EUR"]["paid"], "1000.00")
        self.assertEqual(totals["USD"]["paid"], "0.00")
        self.assertEqual(totals["USD"]["total"], "1234.56")
        rows = self.client.get(path, {"provider": self.data["provider"], "currency": "EUR",
                                      "payment_status": "partially_paid", "claim_status": "pending",
                                      "date_from": "2026-01-01", "date_to": "2026-01-01"}).data["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(self.client.get(path+"?date_from=2026-01-02").data["rows"], [])
        text = self.client.get(path+"?export=csv&currency=USD").content.decode()
        self.assertEqual(list(csv.reader(text.splitlines()))[1][0], "'=1+2")


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL row locks")
class RaceTests(Approved, TransactionTestCase):
    def test_double_payment(self):
        barrier = Barrier(2)

        def pay(n):
            try:
                client = APIClient()
                client.force_authenticate(self.admin)
                barrier.wait(timeout=10)
                return client.post(self.url+"finance/", dict(kind="payment", amount="1000.00",
                    reference=f"P-{n}", date="2026-01-01", currency="EUR"), format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(pay, range(2))), [201, 400])
        self.assertEqual(Payment.objects.count(), 1)
        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM invoices_payment")
