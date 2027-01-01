#!/bin/sh
set -eu
cd "$(dirname "$0")"
docker compose config --quiet
docker compose up -d --build --wait db
docker compose build backend
backend() { docker compose run --rm --no-deps -T backend "$@"; }
backend python manage.py migrate
backend python manage.py index_pdfs
backend python manage.py check
backend python manage.py makemigrations --check --dry-run
backend python manage.py shell -c 'from django.db import connection; assert connection.vendor == "postgresql"; connection.ensure_connection()'
langs=$(backend tesseract --list-langs)
printf '%s\n' "$langs"
for lang in deu eng; do
  printf '%s\n' "$langs" | grep -qx "$lang"
done
backend pdftoppm -v
failed=0
backend python manage.py test -v 2 --testrunner=invoices.verification.VerificationRunner || failed=1
backend python manage.py shell < backend/verify_extraction.py || failed=1
backend python manage.py shell < backend/verify_workflow.py || failed=1
docker compose up -d --no-build backend
exit "$failed"
