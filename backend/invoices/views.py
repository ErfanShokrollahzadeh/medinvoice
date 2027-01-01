from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.utils.cache import patch_cache_control
from hashlib import sha256

from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from . import finance as ledger_service, workflow
from .extraction.service import Busy, Locked, enqueue
from .dashboard import InvoicePagination, reviewer
from .models import ExtractionResult, Invoice, Patient, Provider, record
from .serializers import AuditSerializer, InvoiceSerializer, ResultSerializer


class IsReviewer(permissions.BasePermission):
    def has_permission(self, request, view):
        return reviewer(request.user)


class InvoiceViewSet(mixins.CreateModelMixin, mixins.ListModelMixin,
                     mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                     viewsets.GenericViewSet):
    queryset = Invoice.objects.prefetch_related("items")
    serializer_class = InvoiceSerializer
    permission_classes = [IsReviewer]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ["get", "post", "patch", "head", "options"]

    pagination_class = InvoicePagination

    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        patch_cache_control(response, private=True, no_store=True)
        return response

    def get_queryset(self):
        rows = super().get_queryset().select_related("provider", "patient")
        if self.action != "list":
            return rows
        params = self.request.query_params
        status = params.get("status")
        if status:
            if status not in Invoice.Status.values:
                raise ValidationError({"status": "Unknown invoice status."})
            rows = rows.filter(status=status)
        query = params.get("search", "").strip()
        if query:
            rows = rows.filter(Q(number__icontains=query) | Q(provider__name__icontains=query)
                               | Q(patient__reference__icontains=query))
        return rows

    @action(detail=False)
    def summary(self, request):
        return Response(self.get_queryset().aggregate(**{
            state: Count("id", filter=Q(status=state)) for state in Invoice.Status.values
        }))

    @action(detail=False)
    def references(self, request):
        return Response({"patients": list(Patient.objects.order_by("reference").values("id", "reference")),
                         "providers": list(Provider.objects.order_by("name").values("id", "name"))})

    @action(detail=True)
    def preview(self, request, pk=None):
        invoice = self.get_object()
        try:
            stream = invoice.document.open("rb")
        except OSError:
            raise Http404("Document unavailable.") from None
        response = FileResponse(stream, content_type="application/pdf", filename="invoice.pdf")
        response["X-Frame-Options"] = "SAMEORIGIN"
        response["Content-Security-Policy"] = "frame-ancestors 'self'"
        return response

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method in ("POST", "PATCH") and int(request.META.get("CONTENT_LENGTH") or 0) > 6 * 1024 * 1024:
            raise ValidationError("Request exceeds 6 MiB.")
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
            result = enqueue(invoice.pk, request.user)
        except Locked:
            raise workflow.Conflict("Only drafts can be extracted.")
        except Busy:
            return Response({"detail": "Extraction already in progress."}, status=409)
        result.refresh_from_db()
        return Response(ResultSerializer(result).data,
                        status=503 if result.error == "broker_unavailable" else 202,
                        headers={"Location": request.path, "Retry-After": "1"})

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
        return Response(AuditSerializer(self.get_object().history.select_related("actor"), many=True).data)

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

    @action(detail=True, methods=["get", "post"])
    def finance(self, request, pk=None):
        if request.method == "POST":
            return Response(ledger_service.post_entry(pk, request.user, request.data), status=201)
        with ledger_service.read_snapshot():
            invoice = self.get_object()
            workflow.require_state(invoice, Invoice.Status.APPROVED)
            return Response(ledger_service.Ledger(invoice).detail())

    @action(detail=False)
    def reports(self, request):
        with ledger_service.read_snapshot():
            data = ledger_service.report(request.query_params)
        if request.query_params.get("export") == "csv":
            return ledger_service.csv_report(data)
        return Response(data)
