#!/bin/sh
set -eu
cd "$(dirname "$0")"
# Verify the original database and backend before bringing up the local UI.
sh verify-phase2.sh
docker compose up -d --build --wait frontend
docker compose exec -T frontend npm run lint
docker compose exec -T frontend npm run typecheck
docker compose exec -T frontend npm test

# Separate project, fresh volumes, no published test ports or persistent accounts.
project="medinvoice-test-$(python3 -c 'import secrets;print(secrets.token_hex(6))')"
suite() { docker compose -p "$project" -f compose.yaml -f compose.verify.yaml "$@"; }
cleanup() { suite down -v; }
trap cleanup EXIT
suite up -d --build --wait
export DEMO_PASSWORD="$(python3 -c 'import secrets;print(secrets.token_urlsafe(30))')"
suite exec -T -e DEMO_PASSWORD backend python manage.py shell <<'PY'
import os
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from invoices.models import Provider, Patient
User = get_user_model()
staff = User.objects.create_user("phase4_staff", password=os.environ["DEMO_PASSWORD"])
staff.groups.add(Group.objects.get(name="Staff"))
User.objects.create_superuser("phase4_admin", password=os.environ["DEMO_PASSWORD"])
Provider.objects.create(name="Beispiel Klinik")
Patient.objects.create(reference="SYN-001", display_name="Synthetic patient")
PY
suite exec -T backend python manage.py demo_pdfs /tmp/phase4
suite exec -T frontend mkdir -p /tmp/phase4
suite exec -T backend cat /tmp/phase4/german.pdf | suite exec -T frontend sh -c 'cat > /tmp/phase4/german.pdf'
suite exec -T -e DEMO_PASSWORD frontend npm run e2e
mkdir -p .local/screenshots
suite cp frontend:/app/test-results/overview.png .local/screenshots/overview.png
suite cp frontend:/app/test-results/review.png .local/screenshots/review.png
echo "Phase 4 verified. Open http://127.0.0.1:3000"
