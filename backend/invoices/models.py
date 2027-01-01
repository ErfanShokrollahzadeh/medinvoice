from uuid import uuid4

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Patient(models.Model):
    reference = models.CharField(max_length=40, unique=True)
    display_name = models.CharField(max_length=120)

    def __str__(self):
        return f"{self.reference} — {self.display_name}"


class Provider(models.Model):
    name = models.CharField(max_length=120, unique=True)

    def __str__(self):
        return self.name


def private_key(instance, filename):
    return f"invoices/{uuid4().hex}.pdf"


class Invoice(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        REVIEW = "under_review", "Under Review"

        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class Currency(models.TextChoices):
        USD = "USD"
        EUR = "EUR"
        TRY = "TRY"

    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    patient = models.ForeignKey(Patient, null=True, blank=True, on_delete=models.PROTECT)
    provider = models.ForeignKey(Provider, null=True, blank=True, on_delete=models.PROTECT)
    document = models.FileField(upload_to=private_key)
    sha256 = models.CharField(max_length=64, blank=True, db_index=True, editable=False)
    number = models.CharField(max_length=64, blank=True)
    issue_date = models.DateField(null=True, blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    reviewed = models.BooleanField(default=False)
    acknowledged = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(total__gte=0), name="nonnegative_total"),
            models.CheckConstraint(condition=models.Q(status__in=["draft", "under_review", "approved", "rejected"]), name="known_status"),
            models.CheckConstraint(condition=models.Q(currency__in=["USD", "EUR", "TRY"]), name="known_currency"),
        ]


class ExtractionResult(models.Model):
    invoice = models.OneToOneField(Invoice, related_name="extraction", on_delete=models.CASCADE)
    status = models.CharField(max_length=12, choices=[
        ("running", "Running"), ("completed", "Completed"), ("failed", "Failed")])
    method = models.CharField(max_length=12, blank=True)
    candidates = models.JSONField(default=dict)
    evidence = models.JSONField(default=dict)
    warnings = models.JSONField(default=list)
    error = models.CharField(max_length=64, blank=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True)


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, related_name="items", on_delete=models.CASCADE)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        ordering = ["pk"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gte=0), name="item_nonnegative")]


class ExtractionSnapshot(models.Model):
    """Private evidence from successful attempts superseded by a retry."""
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE)
    started_at = models.DateTimeField()
    method = models.CharField(max_length=12)
    candidates = models.JSONField()
    evidence = models.JSONField()
    warnings = models.JSONField()


class AuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError("Audit history is append-only.")

    def delete(self):
        raise ValueError("Audit history is append-only.")


class AuditLog(models.Model):
    objects = AuditQuerySet.as_manager()
    invoice = models.ForeignKey(Invoice, related_name="history", on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    timestamp = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=40)
    changed_fields = models.JSONField(default=list)
    previous_state = models.CharField(max_length=12, blank=True)
    new_state = models.CharField(max_length=12)
    reason = models.CharField(max_length=300, blank=True)
    acknowledged = models.JSONField(default=list)

    class Meta:
        ordering = ["pk"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Audit history is append-only.")
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit history is append-only.")


def record(invoice, actor, action, fields=(), previous=None, reason="", acknowledged=()):
    AuditLog.objects.create(invoice=invoice, actor=actor, action=action,
                            changed_fields=sorted(fields), reason=reason,
                            previous_state=invoice.status if previous is None else previous,
                            new_state=invoice.status, acknowledged=list(acknowledged))
