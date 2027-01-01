import hashlib
import json
import os
import signal
import subprocess
import sys
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import ExtractionResult, ExtractionSnapshot, Invoice, record
from .worker import MAX_BYTES


class Busy(Exception):
    pass


def run_worker(data):
    process = subprocess.Popen(
        [sys.executable, "-m", "invoices.extraction.worker"],
        cwd=settings.BASE_DIR, start_new_session=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={"PATH": os.environ["PATH"], "OMP_THREAD_LIMIT": "1"})
    try:
        output, _ = process.communicate(data, timeout=40)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return {"error": "timeout"}
    if process.returncode:
        return {"error": "worker_failed"}
    return json.loads(output)


def duplicate_flags(invoice, candidates):
    # All reviewers share one workspace. Check both entered and proposed pairs.
    others = Invoice.objects.exclude(pk=invoice.pk)
    flags = []
    if invoice.sha256 and others.filter(sha256=invoice.sha256).exists():
        flags.append("identical_file")
    pairs = [(invoice.provider.name if invoice.provider_id else None, invoice.number),
             (candidates.get("provider_name"), candidates.get("number"))]
    for provider, number in pairs:
        if not provider or not number:
            continue
        if (others.filter(provider__name__iexact=provider, number__iexact=number).exists()
                or others.filter(extraction__status="completed",
                                 extraction__candidates__provider_name__iexact=provider,
                                 extraction__candidates__number__iexact=number).exists()):
            flags.append("same_provider_number")
            break
    return flags


class Locked(Exception):
    pass


def run(invoice_id, actor=None):
    # Lock only during claim. A crashed worker's lease expires after 90 seconds.
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
        if invoice.status != Invoice.Status.DRAFT:
            raise Locked
        actor = actor or invoice.uploaded_by
        now = timezone.now()
        result = ExtractionResult.objects.filter(invoice=invoice).first()
        if result and result.status == "running" and result.started_at > now - timedelta(seconds=90):
            raise Busy
        if result and result.status == "completed":
            ExtractionSnapshot.objects.create(
                invoice=invoice, started_at=result.started_at, method=result.method,
                candidates=result.candidates, warnings=result.warnings, evidence=result.evidence)
        invoice.reviewed = False
        invoice.acknowledged = []
        invoice.save(update_fields=["reviewed", "acknowledged"])
        record(invoice, actor, "extraction_started")
        result, _ = ExtractionResult.objects.update_or_create(
            invoice=invoice, defaults=dict(status="running", started_at=now, finished_at=None,
                                           candidates={}, evidence={}, warnings=[], error="", method=""))
    try:
        with invoice.document.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            payload = {"error": "file_limit"}
        else:
            digest = hashlib.sha256(data).hexdigest()
            if invoice.sha256 and digest != invoice.sha256:
                payload = {"error": "document_changed"}
            else:
                Invoice.objects.filter(pk=invoice_id, sha256="").update(sha256=digest)
                payload = run_worker(data)
    except (OSError, ValueError):
        payload = {"error": "document_or_worker_unavailable"}
    status = "failed" if "error" in payload else "completed"
    # A late worker cannot replace a newer attempt.
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
        if not ExtractionResult.objects.filter(pk=result.pk, started_at=now, status="running").update(
                **payload, status=status, finished_at=timezone.now()):
            raise Busy
        record(invoice, actor, "extraction_" + status)
        result.refresh_from_db()
    return result
