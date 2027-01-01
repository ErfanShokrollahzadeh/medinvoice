"""Workflow operations run inside the view's invoice row lock."""
from rest_framework import serializers
from rest_framework.exceptions import APIException, ValidationError

from .extraction.service import duplicate_flags
from .models import Invoice, record
from .serializers import InvoiceSerializer

S = Invoice.Status
TRANSITIONS = {
    "submit": (S.DRAFT, S.REVIEW),
    "approve": (S.REVIEW, S.APPROVED),
    "reject": (S.REVIEW, S.REJECTED),
    "reopen": (S.REJECTED, S.DRAFT),
}


class Conflict(APIException):
    status_code = 409


def require_state(invoice, expected):
    if invoice.status != expected:
        raise Conflict(f"Expected {expected}, found {invoice.status}.")


def warnings_for(invoice):
    result = getattr(invoice, "extraction", None)
    warnings = duplicate_flags(invoice, result.candidates if result else {})
    if result:
        warnings.extend(result.warnings)
        if result.error:
            warnings.append("extraction_failed")
    return sorted(set(warnings))


def check_complete(invoice):
    errors = {key: "Required for approval." for key in
              ("number", "issue_date", "patient", "provider", "currency")
              if not getattr(invoice, key)}
    if invoice.patient_id and not invoice.patient.reference.strip():
        errors["patient"] = "Patient needs a reference."
    if invoice.total is None or invoice.total <= 0:
        errors["total"] = "A positive total is required."
    amounts = list(invoice.items.values_list("amount", flat=True))
    if amounts and sum(amounts) != invoice.total:
        errors["items"] = "Item sum must equal invoice total."
    if errors:
        raise ValidationError(errors)


def reason_for(data):
    return serializers.CharField(max_length=300).run_validation(data.get("reason"))


def review(invoice, actor, data):
    require_state(invoice, S.DRAFT)
    if getattr(getattr(invoice, "extraction", None), "status", "") in ("queued", "processing"):
        raise Conflict("Wait for extraction to finish.")
    if data.get("confirm") is not True:
        raise ValidationError({"confirm": "Explicit human confirmation is required."})
    accepted = serializers.ListField(child=serializers.ChoiceField(
        choices=["number", "issue_date", "currency", "total", "items"])).run_validation(
            data.get("accept", []))
    values = {k: v for k, v in data.items() if k not in ("accept", "confirm")}
    candidates = getattr(getattr(invoice, "extraction", None), "candidates", {})
    for field in accepted:
        if field in values or candidates.get(field) is None:
            raise ValidationError({field: "Choose one available candidate or supply a correction."})
        values[field] = candidates[field]
    if values:
        serializer = InvoiceSerializer(invoice, data=values, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
    check_complete(invoice)
    invoice.reviewed = True
    invoice.acknowledged = []
    invoice.save(update_fields=["reviewed", "acknowledged", "updated_at"])
    record(invoice, actor, "review", [*values, "reviewed"])


def acknowledge(invoice, actor, data):
    if invoice.status not in (S.DRAFT, S.REVIEW) or not invoice.reviewed:
        raise Conflict("Review the invoice before acknowledging warnings.")
    warnings = warnings_for(invoice)
    if not warnings or data.get("warnings") != warnings:
        raise ValidationError({"warnings": "Submit the exact current warning list.", "current": warnings})
    reason = reason_for(data)
    invoice.acknowledged = warnings
    invoice.save(update_fields=["acknowledged", "updated_at"])
    record(invoice, actor, "acknowledge", ["acknowledged"], reason=reason, acknowledged=warnings)


def transition(invoice, actor, action, data):
    previous, target = TRANSITIONS[action]
    require_state(invoice, previous)
    reason = reason_for(data) if action == "reject" else ""
    if action in ("submit", "approve"):
        check_complete(invoice)
        if not invoice.reviewed:
            raise ValidationError({"review": "Human review required."})
        if action == "approve":
            pending = sorted(set(warnings_for(invoice)) - set(invoice.acknowledged))
            if pending:
                raise ValidationError({"warnings": pending, "detail": "Acknowledge warnings first."})
    if action == "reopen":
        invoice.reviewed = False
        invoice.acknowledged = []
    invoice.status = target
    invoice.save(update_fields=["status", "reviewed", "acknowledged", "updated_at"])
    record(invoice, actor, action, ["status"], previous, reason)
