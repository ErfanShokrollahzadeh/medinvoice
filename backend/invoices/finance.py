"""Synthetic ledger. All commands serialize on the approved invoice row."""
import csv
import re
from contextlib import contextmanager
from decimal import Decimal

from django.db import connection, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Invoice, Payment, Reimbursement, record
from .workflow import Conflict, require_state

ZERO = Decimal("0.00")
OPERATIONS = ("payment", "reverse_payment", "claim", "receipt", "reverse", "reject", "void")
MONEY = ("total", "paid", "outstanding", "claimed", "expected", "received", "due", "out_of_pocket")


class Money(serializers.DecimalField):
    def __init__(self):
        super().__init__(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False)

    def to_internal_value(self, value):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", value):
            raise ValidationError("Use a positive decimal string with at most two decimal places.")
        return super().to_internal_value(value)


class Command(serializers.Serializer):
    kind = serializers.ChoiceField(choices=OPERATIONS)
    reference = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$")
    currency = serializers.ChoiceField(choices=Invoice.Currency.values)
    date = serializers.DateField()
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    amount = Money()
    expected = Money()
    target = serializers.IntegerField(min_value=1, required=False)

    def validate(self, data):
        kind = data["kind"]
        specific = {"payment": {"amount"}, "claim": {"amount", "expected"},
                    "receipt": {"amount", "target"}}.get(kind, {"target"})
        if set(self.initial_data) - {"kind", "reference", "currency", "date", "notes"} != specific:
            raise ValidationError("Required transaction fields: " + ", ".join(sorted(specific)))
        if kind in ("reverse_payment", "reverse", "void", "reject") and not data["notes"]:
            raise ValidationError({"notes": "Provide a reason."})
        if data["date"] > timezone.localdate():
            raise ValidationError({"date": "Future entries are not allowed."})
        data["reference"] = data["reference"].upper()
        return data


@contextmanager
def read_snapshot():
    # Payment and claim rows use separate SELECTs. Do not mix two commits.
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        if outermost and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield


def price(amount):
    return format(amount, ".2f")


class Ledger:
    def __init__(self, invoice):
        self.invoice = invoice
        self.payments = list(invoice.payment_set.all())
        self.entries = list(invoice.reimbursement_set.all())
        self.cancelled = {p.reversal_of_id for p in self.payments if p.reversal_of_id}
        self.closed = {r.reversal_of_id for r in self.entries if r.reversal_of_id}
        self.paid = sum((p.amount for p in self.payments
                         if not p.reversal_of_id and p.pk not in self.cancelled), ZERO)
        self.received = sum((r.amount for r in self.entries
                             if r.kind == "receipt" and r.pk not in self.closed), ZERO)
        claims = [r for r in self.entries if r.kind == "claim" and r.pk not in self.closed]
        self.claim = claims[-1] if claims else None
        self.claimed = self.claim.amount if self.claim else ZERO
        self.expected = self.claim.expected if self.claim else ZERO

    def summary(self):
        invoice = self.invoice
        outstanding = invoice.total - self.paid
        due = self.expected - self.received
        status = "unpaid" if not self.paid else "partially_paid" if outstanding else "paid"
        claim_status = "none"
        if self.claim:
            claim_status = "pending" if not self.received else "partially_reimbursed" if due else "reimbursed"
        elif self.entries and self.entries[-1].kind == "reject":
            claim_status = "rejected"
        flags = []
        if outstanding:
            flags.append("payment_due")
        if due:
            flags.append("reimbursement_due")
        if self.claimed > self.expected:
            flags.append("coverage_gap")
        if claim_status == "rejected":
            flags.append("claim_rejected")
        return dict(id=invoice.pk, number=invoice.number, provider=invoice.provider.name,
                    issue_date=invoice.issue_date.isoformat(), currency=invoice.currency,
                    payment_status=status, claim_status=claim_status, flags=flags,
                    claim_id=self.claim.pk if self.claim else None,
                    total=price(invoice.total), paid=price(self.paid), outstanding=price(outstanding),
                    claimed=price(self.claimed), expected=price(self.expected), received=price(self.received),
                    due=price(due), out_of_pocket=price(self.paid - self.received))

    def detail(self):
        rows = []
        for entry in self.payments + self.entries:
            payment = isinstance(entry, Payment)
            kind = ("reverse_payment" if entry.reversal_of_id else "payment") if payment else entry.kind
            closed = entry.pk in (self.cancelled if payment else self.closed)
            rows.append(dict(id=entry.pk, kind=kind, date=entry.date, reference=entry.reference,
                             actor=entry.actor.username, notes=entry.notes, amount=price(entry.amount),
                             expected=price(entry.expected) if getattr(entry, "expected", None) else None,
                             currency=entry.currency, reversal_of=entry.reversal_of_id,
                             claim_id=getattr(entry, "claim_id", None), created_at=entry.created_at,
                             status="closed" if closed else "recorded"))
        return {"summary": self.summary(), "history": sorted(rows, key=lambda row: row["created_at"])}

    def apply(self, data):
        kind = data.pop("kind")
        target = data.pop("target", None)
        if data["currency"] != self.invoice.currency:
            raise ValidationError("Currency must match the invoice.")
        if any(row.reference == data["reference"] for row in self.payments + self.entries):
            raise Conflict("Reference already recorded. Check history before retrying.")
        if kind == "payment":
            if self.paid + data["amount"] > self.invoice.total:
                raise ValidationError("Payment exceeds the outstanding balance.")
        elif kind == "claim":
            if self.claim:
                raise Conflict("Close the active claim before recording a replacement.")
            if data["expected"] > data["amount"] or data["amount"] > self.paid:
                raise ValidationError("Expected must not exceed claimed, and claimed must not exceed paid.")
        elif kind == "receipt":
            if not self.claim or target != self.claim.pk:
                raise Conflict("Select the current claim.")
            if data["date"] < self.claim.date or data["amount"] + self.received > self.expected:
                raise ValidationError("Check the claim date and remaining reimbursement.")
            data["claim"] = self.claim
        else:
            if kind == "reverse_payment":
                original = next((p for p in self.payments if p.pk == target
                                 and not p.reversal_of_id and p.pk not in self.cancelled), None)
                if original and self.paid - original.amount < self.claimed:
                    raise Conflict("Reverse receipts and close the claim before reducing eligible payments.")
            elif kind == "reverse":
                original = next((r for r in self.entries if r.pk == target
                                 and r.kind == "receipt" and r.pk not in self.closed), None)
                data["claim"] = self.claim
            else:
                original = self.claim
                if self.received:
                    raise Conflict("Reverse receipts before closing a claim.")
            if not original or original.pk != target:
                raise Conflict("Original record unavailable or already closed.")
            if data["date"] < original.date:
                raise ValidationError("Correction predates the original.")
            data.update(amount=original.amount, reversal_of=original)
        if kind in ("payment", "reverse_payment"):
            return Payment.objects.create(**data)
        return Reimbursement.objects.create(kind=kind, **data)


@transaction.atomic
def post_entry(pk, actor, payload):
    if not (actor.is_active and actor.is_superuser):
        raise PermissionDenied("Admin required.")
    invoice = get_object_or_404(Invoice.objects.select_for_update(), pk=pk)
    require_state(invoice, Invoice.Status.APPROVED)
    command = Command(data=payload)
    command.is_valid(raise_exception=True)
    kind = command.validated_data["kind"]
    entry = Ledger(invoice).apply(dict(command.validated_data, invoice=invoice, actor=actor))
    record(invoice, actor, "finance_" + kind, [f"{entry._meta.model_name}.{entry.pk}"],
           reason=entry.notes if kind in ("reverse_payment", "reverse", "void", "reject") else "")
    return Ledger(invoice).detail()


class Filters(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    provider = serializers.IntegerField(min_value=1, required=False)
    currency = serializers.ChoiceField(choices=Invoice.Currency.values, required=False)
    payment_status = serializers.ChoiceField(choices=["unpaid", "partially_paid", "paid"], required=False)
    claim_status = serializers.ChoiceField(choices=[
        "none", "pending", "partially_reimbursed", "reimbursed", "rejected"], required=False)


def report(params):
    unknown = set(params) - set(Filters().fields) - {"export", "format"}
    if unknown or params.get("export") not in (None, "csv"):
        raise ValidationError("Unsupported report filter or export format.")
    filters = Filters(data=params)
    filters.is_valid(raise_exception=True)
    options = dict(filters.validated_data)
    if "date_from" in options and "date_to" in options and options["date_from"] > options["date_to"]:
        raise ValidationError("Start date must precede end date.")
    query = {"status": "approved"}
    for key, field in [("provider", "provider_id"), ("currency", "currency"),
                       ("date_from", "issue_date__gte"), ("date_to", "issue_date__lte")]:
        if key in options:
            query[field] = options.pop(key)
    invoices = Invoice.objects.filter(**query).select_related("provider").prefetch_related(
        "payment_set", "reimbursement_set")
    rows, totals = [], {}
    for invoice in invoices:
        row = Ledger(invoice).summary()
        if any(row[k] != v for k, v in options.items()):
            continue
        rows.append(row)
        group = totals.setdefault(invoice.currency, dict.fromkeys(MONEY, ZERO))
        for key in MONEY:
            group[key] += Decimal(row[key])
    return {"rows": rows, "totals": {unit: {k: price(v) for k, v in group.items()}
                                     for unit, group in totals.items()}}


def csv_report(data):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="simulated-invoices.csv"'
    writer = csv.writer(response, quoting=csv.QUOTE_ALL)
    columns = ["number", "provider", "issue_date", "currency", "payment_status", "claim_status", *MONEY]
    writer.writerow(columns)
    for row in data["rows"]:
        writer.writerow(["'" + row[k] if k in ("provider", "number") else row[k] for k in columns])
    return response
