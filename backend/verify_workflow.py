"""Continue the committed live-worker check in the disposable stack."""
from verify_extraction import base, client, get_user_model, wait_for_job
from invoices.models import Patient, Provider


def post(action, **data):
    response = client.post(base + action + "/", data, format="json")
    if response.status_code != 200:
        raise SystemExit(f"Workflow failed at {action}: HTTP {response.status_code}")
    return response.data


client.patch(base, {"number": "MANUAL"}, format="json")
wait_for_job(base + "extraction/")
if client.get(base).data["number"] != "MANUAL":
    raise SystemExit("Retry changed manual edits")
review = post("review", confirm=True, patient=Patient.objects.get(reference="SYN-001").pk,
              provider=Provider.objects.get(name="Beispiel Klinik").pk,
              number="MANUAL", issue_date="2026-03-15", total="1234.56")
if review["warnings"]:
    post("acknowledge", warnings=review["warnings"], reason="Synthetic manual review")
post("submit")
client.force_authenticate(get_user_model().objects.get(username="phase4_admin"))
approved = post("approve")
events = [row["action"] for row in client.get(base + "audit/").data]
if approved["status"] != "approved" or events.count("extraction_completed") != 2 or events[-2:] != ["submit", "approve"]:
    raise SystemExit("Unexpected workflow or duplicate audit events")
print("Real worker retry, manual edit preservation and approval verified")
