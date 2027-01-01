import re

from rest_framework import serializers

from .models import Invoice, ExtractionResult, InvoiceItem, AuditLog
from .extraction.worker import MAX_BYTES
from .extraction.service import duplicate_flags


MAX_SIZE = MAX_BYTES


class ItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = ("description", "amount")


class AuditSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = AuditLog
        fields = ("id", "invoice", "actor", "actor_name", "action", "timestamp", "changed_fields",
                  "previous_state", "new_state", "reason", "acknowledged")
        read_only_fields = fields


class InvoiceSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True, default=None)
    patient_reference = serializers.CharField(source="patient.reference", read_only=True, default=None)
    items = ItemSerializer(many=True, required=False, max_length=200)
    document = serializers.FileField(write_only=True)

    class Meta:
        model = Invoice
        fields = ("id", "provider_name", "patient_reference", "document", "uploaded_by", "patient", "provider", "number",
                  "issue_date", "total", "currency", "status", "items", "reviewed", "acknowledged", "created_at", "updated_at")
        read_only_fields = ("id", "provider_name", "patient_reference", "status", "reviewed", "acknowledged", "uploaded_by", "created_at", "updated_at")

    def update(self, instance, validated_data):
        # A concurrent review must not write back a stale document hash.
        items = validated_data.pop("items", None)
        if items is not None:
            instance.items.all().delete()
            InvoiceItem.objects.bulk_create([InvoiceItem(invoice=instance, **row) for row in items])
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=[*validated_data, "updated_at"])
        return instance

    def validate_document(self, file):
        if file.size > MAX_SIZE:
            raise serializers.ValidationError("Maximum size is 5 MiB.")
        if not file.name.lower().endswith(".pdf") or file.content_type != "application/pdf":
            raise serializers.ValidationError("Upload a PDF with application/pdf content type.")
        # Envelope check only. Never parse or execute untrusted content here.
        header = file.read(10)
        file.seek(max(0, file.size - 1024))
        tail = file.read().rstrip()
        file.seek(0)
        if not re.match(rb"%PDF-(1\.[0-7]|2\.0)[\r\n]", header) or not tail.endswith(b"%%EOF"):
            raise serializers.ValidationError("Missing PDF header or end marker.")
        return file

    def validate(self, attrs):
        if "status" in self.initial_data:
            raise serializers.ValidationError({"status": "Use the workflow actions."})
        if not self.instance and "items" in self.initial_data:
            raise serializers.ValidationError("Add items after upload.")
        if "items" in attrs:
            for row in attrs["items"]:
                if not row.get("description") or row.get("amount") is None:
                    raise serializers.ValidationError({"items": "Each row needs description and amount."})
        if self.instance and ("items" in attrs or "total" in attrs):
            rows = attrs.get("items")
            amounts = ([row["amount"] for row in rows] if rows is not None
                       else list(self.instance.items.values_list("amount", flat=True)))
            if amounts and sum(amounts) != attrs.get("total", self.instance.total):
                raise serializers.ValidationError({"items": "Item sum must equal invoice total."})
        forbidden = set(self.initial_data) - set(self.fields) | (
            set(self.initial_data) & set(self.Meta.read_only_fields)
        )
        if forbidden:
            raise serializers.ValidationError("Unknown or read-only field.")
        if self.instance and "document" in attrs:
            raise serializers.ValidationError("The original document cannot be replaced.")
        if not attrs:
            raise serializers.ValidationError("Supply at least one field.")
        return attrs


class ResultSerializer(serializers.ModelSerializer):
    duplicates = serializers.SerializerMethodField()

    class Meta:
        model = ExtractionResult
        fields = ("invoice", "job_id", "attempts", "expires_at", "status", "method", "error", "warnings", "candidates",
                  "evidence", "duplicates", "started_at", "finished_at")
        read_only_fields = fields

    def get_duplicates(self, result):
        return duplicate_flags(result.invoice, result.candidates)
