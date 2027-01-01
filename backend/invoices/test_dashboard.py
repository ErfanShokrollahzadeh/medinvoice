from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from rest_framework.test import APIClient, APITestCase

from .models import Provider, Patient
from .tests import upload


class DashboardTests(APITestCase):
    def setUp(self):
        self.enterContext(self.settings(MEDIA_ROOT=self.enterContext(TemporaryDirectory())))
        self.user = get_user_model().objects.create_user("reviewer", password="only-for-tests")
        self.user.groups.add(Group.objects.get_or_create(name="Staff")[0])

    def test_session(self):
        client = APIClient(enforce_csrf_checks=True)
        path = "/api/session/"
        self.assertIsNone(client.get(path).json()["user"])
        credentials = {"username": "reviewer", "password": "only-for-tests"}
        self.assertEqual(client.post(path, credentials, format="json").status_code, 403)
        headers = {"HTTP_ORIGIN": "http://localhost:3000", "HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
        self.assertEqual(client.post(path, credentials, format="json", **headers).json()["user"]["role"], "Staff")
        self.assertEqual(client.delete(path).status_code, 403)
        headers["HTTP_X_CSRFTOKEN"] = client.cookies["csrftoken"].value
        self.assertEqual(client.delete(path, **headers).status_code, 200)
        self.assertEqual(client.get("/api/invoices/").status_code, 403)

    def test_queue(self):
        self.client.force_authenticate(self.user)
        base = "/api/invoices/"
        provider = Provider.objects.create(name="Demo Clinic")
        patient = Patient.objects.create(reference="REF-8", display_name="Synthetic")
        for number in ("FIRST", "SECOND"):
            result = self.client.post(base, dict(number=number, currency="EUR", document=upload(),
                                                provider=provider.pk, patient=patient.pk))
        self.assertEqual(self.client.get(base+"summary/").data["draft"], 2)
        self.assertEqual(self.client.get(base+"references/").data["patients"][0]["reference"], "REF-8")
        page = self.client.get(base+"?search=clinic&status=draft&page_size=1&page=2").data
        self.assertEqual(page["results"][0]["number"], "FIRST")
        self.assertEqual(self.client.get(base+"?search=ref-8&status=approved").data["count"], 0)
        preview = base + str(result.data["id"]) + "/preview/"
        response = self.client.get(preview)
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response["Content-Disposition"].startswith("inline"))
        self.assertEqual(response["Content-Security-Policy"], "frame-ancestors 'self'")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF"))
        for user in (None, get_user_model().objects.create_user("outsider")):
            self.client.force_authenticate(user)
            for url in (preview, base+"summary/", base+"references/"):
                self.assertEqual(self.client.get(url).status_code, 403)
