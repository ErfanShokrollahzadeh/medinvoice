import hashlib
import logging
from uuid import uuid4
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
                or others.filter(extraction__status="succeeded",
                                 extraction__candidates__provider_name__iexact=provider,
                                 extraction__candidates__number__iexact=number).exists()):
            flags.append("same_provider_number")
            break
    return flags


class Locked(Exception):
    pass


ACTIVE = ("queued", "processing")
MAX_ATTEMPTS = 2
TRANSIENT = {"timeout", "worker_failed", "document_or_worker_unavailable"}
log = logging.getLogger(__name__)


def publish(invoice_id, job_id, delay):
    from ..tasks import extract_invoice
    extract_invoice.apply_async(args=[invoice_id, job_id], countdown=delay, retry=False)


def dispatch(invoice_id, job_id, delay=0):
    try:
        publish(invoice_id, job_id, delay)
    except Exception:
        # Publishing can fail after delivery. Never invalidate a task already claimed.
        log.warning("publish_failed", extra={"event": "publish_failed"})
        with transaction.atomic():
            invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
            result = ExtractionResult.objects.filter(invoice=invoice, job_id=job_id, status="queued").first()
            if result:
                finish(invoice, result, {"error": "broker_unavailable"})


def queue(result, delay=0):
    invoice_id, job_id = result.invoice_id, str(result.job_id)
    transaction.on_commit(lambda: dispatch(invoice_id, job_id, delay))


def finish(invoice, result, payload):
    result.status = "failed" if "error" in payload else "succeeded"
    for field, value in payload.items():
        setattr(result, field, value)
    result.finished_at = timezone.now()
    result.expires_at = None
    result.save()
    action = "extraction_failed" if result.error else "extraction_completed"
    record(invoice, result.requested_by, action)
    log.info(action, extra={"event": action})


@transaction.atomic
def enqueue(invoice_id, actor):
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    if invoice.status != Invoice.Status.DRAFT:
        raise Locked
    now = timezone.now()
    result = ExtractionResult.objects.filter(invoice=invoice).first()
    if result and result.status in ACTIVE:
        if result.expires_at and result.expires_at > now:
            raise Busy
        finish(invoice, result, {"error": "lease_expired"})
    if result and result.status == "succeeded":
        ExtractionSnapshot.objects.create(
            invoice=invoice, started_at=result.started_at, method=result.method,
            candidates=result.candidates, warnings=result.warnings, evidence=result.evidence)
    invoice.reviewed = False
    invoice.acknowledged = []
    invoice.save(update_fields=["reviewed", "acknowledged"])
    record(invoice, actor, "extraction_started")
    result, _ = ExtractionResult.objects.update_or_create(invoice=invoice, defaults=dict(
        requested_by=actor, job_id=uuid4(), attempts=0, status="queued", started_at=now,
        expires_at=now+timedelta(minutes=3), finished_at=None, candidates={}, evidence={},
        warnings=[], error="", method=""))
    queue(result)
    return result


def process(invoice):
    invoice_id = invoice.pk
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
    return payload


def execute(invoice_id, job_id):
    # An attempt number fences late completions, even on redelivery of the same UUID.
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
        result = ExtractionResult.objects.filter(invoice=invoice, job_id=job_id, status="queued").first()
        if not result:
            return
        result.attempts += 1
        attempt = result.attempts
        result.status = "processing"
        result.expires_at = timezone.now() + timedelta(seconds=90)
        result.save()
    try:
        payload = process(invoice)
    except Exception:
        payload = {"error": "worker_failed"}
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
        result = ExtractionResult.objects.filter(invoice=invoice, job_id=job_id,
            status="processing", attempts=attempt).first()
        if not result:
            return
        if payload.get("error") in TRANSIENT and attempt < MAX_ATTEMPTS:
            requeue(result)
        else:
            finish(invoice, result, payload)


def requeue(result):
    result.status = "queued"
    result.expires_at = timezone.now() + timedelta(minutes=3)
    result.save()
    queue(result, delay=3)


def recover():
    expired = ExtractionResult.objects.filter(status__in=ACTIVE, expires_at__lte=timezone.now())
    for pk in list(expired.values_list("invoice_id", flat=True)[:100]):
        with transaction.atomic():
            invoice = Invoice.objects.select_for_update().get(pk=pk)
            result = expired.filter(invoice=invoice, expires_at__lte=timezone.now()).first()
            if not result:
                continue
            if result.status == "processing" and result.attempts < MAX_ATTEMPTS:
                requeue(result)
            else:
                finish(invoice, result, {"error": "lease_expired"})
