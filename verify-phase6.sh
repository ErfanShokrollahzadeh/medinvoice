#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
project="medinvoice-check-$(python3 -c 'import secrets;print(secrets.token_hex(6))')"
out="artifacts/$project"
mkdir -p "$out" .local
export MEDINVOICE_ENV_FILE="$PWD/.local/$project.env"
python3 scripts/init_env.py "$MEDINVOICE_ENV_FILE"
suite() { docker compose --env-file "$MEDINVOICE_ENV_FILE" -p "$project" -f compose.yaml -f compose.verify.yaml "$@"; }
backend() { suite exec -T backend "$@"; }
frontend() { suite exec -T frontend "$@"; }
started=0
cleanup() {
  result=$?
  trap - EXIT
  set +e
  if [ "$started" = 1 ]; then suite down --volumes --remove-orphans || result=1; fi
  rm -f "$MEDINVOICE_ENV_FILE"
  echo "Verification exit $result. Reports in $out"
  exit "$result"
}
trap cleanup EXIT
suite config --quiet
docker info >/dev/null
started=1
suite up -d --build --wait --wait-timeout 240
backend python manage.py migrate --check
backend python manage.py check
backend python manage.py makemigrations --check --dry-run
backend python -m pip check
backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/?full=1', timeout=10).read())"
langs=$(backend tesseract --list-langs)
for lang in deu eng; do grep -qx "$lang" <<<"$langs"; done
backend pdftoppm -v
failed=0
backend python manage.py test -v 2 --testrunner=invoices.verification.VerificationRunner 2>&1 | tee "$out/backend.log" || failed=1
suite cp backend:/tmp/backend-counts.json "$out/backend.json" || failed=1
frontend npm run lint 2>&1 | tee "$out/lint.log" || failed=1
frontend npm run typecheck 2>&1 | tee "$out/types.log" || failed=1
frontend npm test 2>&1 | tee "$out/frontend.tap" || failed=1
# The browser target inherits the dashboard Docker build, which runs npm run build.
frontend test -s .next/BUILD_ID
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
suite exec -T -e DEMO_PASSWORD -e PLAYWRIGHT_JSON_OUTPUT_FILE=/tmp/browser.json frontend npm run e2e -- --reporter=list,json || failed=1
unset DEMO_PASSWORD
suite cp frontend:/tmp/browser.json "$out/browser.json" || failed=1
suite cp frontend:/app/test-results "$out/screenshots" || failed=1
suite exec -T -e VERIFICATION_STACK=1 backend python manage.py shell < backend/verify_workflow.py 2>&1 | tee "$out/worker.log" || failed=1
python3 scripts/summary.py "$out" | tee "$out/summary.txt" || failed=1
if [ "$failed" -ne 0 ]; then echo "Verification incomplete"; exit 1; fi
echo "Phase 6 passed. The disposable stack will be removed."
