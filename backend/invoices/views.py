from hashlib import sha256

from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from . import workflow
from .extraction.service import Busy, Locked, run
from .models import ExtractionResult, Invoice, record
from .serializers import AuditSerializer, InvoiceSerializer, ResultSerializer


class IsReviewer(permissions.BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and user.is_active and (
            user.is_superuser or user.groups.filter(name="Staff").exists()
        )


class InvoiceViewSet(mixins.CreateModelMixin, mixins.ListModelMixin,
                     mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                     viewsets.GenericViewSet):
    queryset = Invoice.objects.prefetch_related("items")
    serializer_class = InvoiceSerializer
    permission_classes = [IsReviewer]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method in ("POST", "PATCH") and not isinstance(request.data, dict):
            raise ValidationError("Expected a request object.")

    def perform_create(self, serializer):
        invoice = Invoice(uploaded_by=self.request.user, **serializer.validated_data)
        invoice.sha256 = sha256(invoice.document.read()).hexdigest()
        invoice.document.seek(0)
        try:
            with transaction.atomic():
                invoice.save()
                record(invoice, self.request.user, "create", previous="")
        except (DatabaseError, OSError) as exc:
            # File writes do not roll back with the database.
            if invoice.document._committed:
                invoice.document.delete(save=False)
            raise APIException("Unable to save invoice.") from exc
        serializer.instance = invoice

    @action(detail=True, methods=["get", "post"])
    def extraction(self, request, pk=None):
        invoice = self.get_object()
        if request.method != "POST":
            result = get_object_or_404(ExtractionResult, invoice=invoice)
            return Response(ResultSerializer(result).data)
        try:
            result = run(invoice.pk, request.user)
        except Locked:
            raise workflow.Conflict("Only drafts can be extracted.")
        except Busy:
            return Response({"detail": "Extraction already in progress."}, status=409)
        code = 200
        if result.error:
            code = 422
            if result.error == "timeout":
                code = 504
            elif result.error in {"dependency_unavailable", "worker_failed",
                                  "document_or_worker_unavailable", "ocr_failed"}:
                code = 503
        return Response(ResultSerializer(result).data, status=code)

    def locked(self):
        invoice = get_object_or_404(Invoice.objects.select_for_update(), pk=self.kwargs["pk"])
        self.check_object_permissions(self.request, invoice)
        return invoice

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        invoice = self.locked()
        workflow.require_state(invoice, Invoice.Status.DRAFT)
        serializer = self.get_serializer(invoice, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        fields = list(serializer.validated_data)
        serializer.save(reviewed=False, acknowledged=[])
        record(invoice, request.user, "edit", fields)
        return Response(serializer.data)

    @action(detail=True, methods=["get"])
    def audit(self, request, pk=None):
        return Response(AuditSerializer(self.get_object().history.all(), many=True).data)

    @action(detail=True, methods=["get", "post"])
    @transaction.atomic
    def review(self, request, pk=None):
        invoice = self.locked()
        if request.method == "POST":
            workflow.review(invoice, request.user, request.data)
        return Response({"invoice": InvoiceSerializer(invoice).data,
                         "warnings": workflow.warnings_for(invoice)})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def acknowledge(self, request, pk=None):
        invoice = self.locked()
        workflow.acknowledge(invoice, request.user, request.data)
        return Response(InvoiceSerializer(invoice).data)

    @transaction.atomic
    def change_state(self, request):
        if self.action in ("approve", "reject") and not request.user.is_superuser:
            self.permission_denied(request, message="Admin permission required.")
        invoice = self.locked()
        workflow.transition(invoice, request.user, self.action, request.data)
        return Response(InvoiceSerializer(invoice).data)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self.change_state(request)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self.change_state(request)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self.change_state(request)

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        return self.change_state(request)
