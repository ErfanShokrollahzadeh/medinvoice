from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .extraction import service
from .models import ExtractionResult
from .test_extraction import DE, payload
from .test_workflow import Setup


class JobTests(Setup, APITestCase):
    def setUp(self):
        super().setUp()
        self.send = self.enterContext(patch.object(service, "publish"))

    def queue(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url + "extraction/")
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.data["status"], "queued")
        return response.data["job_id"]

    def test_duplicate_delivery(self):
        key = self.queue()
        self.send.assert_called_once_with(self.invoice.pk, key, 0)
        self.post("extraction", status=409)
        self.post("review", self.data, status=409)
        with patch.object(service, "run_worker", return_value=payload(DE)) as worker:
            for _ in range(2):
                service.execute(self.invoice.pk, key)
            worker.assert_called_once()
        self.assertEqual(self.invoice.extraction.status, "succeeded")
        self.assertEqual(self.invoice.history.filter(action="extraction_completed").count(), 1)

    def test_unavailable_broker(self):
        self.send.side_effect = ConnectionError("hidden credentials")
        self.queue()
        response = self.client.get(self.url+"extraction/")
        self.assertEqual(response.data["error"], "broker_unavailable")
        self.assertNotIn(b"hidden", response.content)
        self.assertEqual(self.invoice.history.filter(action="extraction_failed").count(), 1)

    def test_crash_retry_and_lease_fencing(self):
        key = self.queue()
        expired = timezone.now() - timedelta(seconds=1)
        ExtractionResult.objects.update(status="processing", attempts=1, expires_at=expired)
        with self.captureOnCommitCallbacks(execute=True):
            service.recover()
        self.send.assert_called_with(self.invoice.pk, key, 3)
        with patch.object(service, "process", side_effect=RuntimeError("private")):
            service.execute(self.invoice.pk, key)
        self.assertEqual(ExtractionResult.objects.get().error, "worker_failed")
        new = self.queue()
        service.execute(self.invoice.pk, key)
        self.assertEqual(str(ExtractionResult.objects.get().job_id), new)
        ExtractionResult.objects.update(expires_at=expired)
        service.recover()
        service.recover()
        self.assertEqual(self.invoice.history.filter(action="extraction_failed").count(), 2)

    def test_transient_retry(self):
        key = self.queue()
        with patch.object(service, "process", side_effect=[{"error": "timeout"}, payload(DE)]):
            with self.captureOnCommitCallbacks(execute=True):
                service.execute(self.invoice.pk, key)
            self.send.assert_called_with(self.invoice.pk, key, 3)
            service.execute(self.invoice.pk, key)
        result = ExtractionResult.objects.get()
        self.assertEqual((result.status, result.attempts), ("succeeded", 2))
        self.assertFalse(self.invoice.history.filter(action="extraction_failed").exists())

    @override_settings(LOCAL_DEMO=False)
    def test_deployment_rejects_demo_user(self):
        from django.core.management import call_command, CommandError
        with self.assertRaises(CommandError):
            call_command("seed_demo", noinput=True)

    def test_health_and_redaction(self):
        import logging
        from config.logging import SafeFormatter
        self.assertEqual(self.client.get("/health/").json(), {"web": True, "database": True})
        message = logging.LogRecord("django", 40, "/private", 1, "synthetic-secret", (), None)
        self.assertNotIn("synthetic-secret", SafeFormatter().format(message))

    def test_manual_fields_are_preserved_during_processing(self):
        key = self.queue()
        self.client.patch(self.url, {"number": "MANUAL"})
        with patch.object(service, "process", return_value=payload(DE)):
            service.execute(self.invoice.pk, key)
        self.assertEqual(self.client.get(self.url).data["number"], "MANUAL")
        self.assertEqual(self.invoice.extraction.candidates["number"], "DE-123")
