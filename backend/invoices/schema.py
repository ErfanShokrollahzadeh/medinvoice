"""Small explicit OpenAPI contract shared by the upload and edit operations."""
from django.http import JsonResponse
from django.shortcuts import render

from .models import Invoice


def docs(request):
    return render(request, "docs.html")


metadata = {
    "number": {"type": "string", "maxLength": 64},
    "patient": {"type": "integer", "nullable": True},
    "provider": {"type": "integer", "nullable": True},
    "issue_date": {"type": "string", "format": "date", "nullable": True},
    "total": {"type": "string", "nullable": True, "example": "42.50",
              "description": "Nonnegative decimal, up to 10 whole digits and 2 fractional digits"},
    "currency": {"type": "string", "enum": Invoice.Currency.values},

}
record = {"$ref": "#/components/schemas/Invoice"}
page = {"type": "object", "properties": {
    "count": {"type": "integer"},
    "next": {"type": "string", "nullable": True},
    "previous": {"type": "string", "nullable": True},
    "results": {"type": "array", "items": record},
}}


def operation(summary, result=record, status="200", **kwargs):
    return {
        "summary": summary, **kwargs,
        "responses": {
            status: {"description": "Success", "content": {"application/json": {"schema": result}}},
            "409": {"description": "Invoice state conflicts with this action"},
            "400": {"description": "Invalid input"},
            "403": {"description": "Login, reviewer role or CSRF token missing"},
            "404": {"description": "Invoice or page not found"},
        },
    }


def body(media, properties, required=None):
    shape = {"type": "object", "properties": properties, "additionalProperties": False,
             "minProperties": 1}
    if required:
        shape["required"] = required
    return {"required": True, "content": {media: {"schema": shape}}}


result_ref = {"$ref": "#/components/schemas/ExtractionResult"}
result_schema = {"type": "object", "properties": {
    "invoice": {"type": "integer"},
    "status": {"type": "string", "enum": ["queued", "processing", "succeeded", "failed"]},
    "method": {"type": "string", "enum": ["", "pypdf", "ocr", "mixed"]},
    "error": {"type": "string"},
    "warnings": {"type": "array", "items": {"type": "string"}},
    "duplicates": {"type": "array", "items": {"type": "string",
                   "enum": ["identical_file", "same_provider_number"]}},
    "candidates": {"type": "object", "properties": {
        **{name: {"type": "string", "nullable": True} for name in
           ("number", "provider_name", "patient_reference", "issue_date", "currency", "total")},
        "items": {"type": "array", "nullable": True, "items": {"type": "object",
                  "properties": {"description": {"type": "string"}, "amount": {"type": "string"}}}},
    }},
    "evidence": {"type": "object", "additionalProperties": {"type": "array",
                 "items": {"type": "object", "properties": {
                     "page": {"type": "integer"}, "excerpt": {"type": "string"}}}}},
    "job_id": {"type": "string", "format": "uuid"},
    "attempts": {"type": "integer"},
    "expires_at": {"type": "string", "format": "date-time", "nullable": True},
    "started_at": {"type": "string", "format": "date-time"},
    "finished_at": {"type": "string", "format": "date-time", "nullable": True},
}}


def extraction_post():
    spec = operation("Queue PDF extraction and poll GET for results", result_ref, "202")
    spec["responses"]["409"] = {"description": "Another attempt owns the invoice"}
    spec["responses"]["503"] = {"description": "Broker unavailable. Retry after recovery.",
                                 "content": {"application/json": {"schema": result_ref}}}
    return spec


strings = {"type": "array", "items": {"type": "string"}}
editable = {**metadata, "items": {
    "type": "array", "maxItems": 200,
    "items": {"type": "object", "required": ["description", "amount"],
              "properties": {"description": {"type": "string", "maxLength": 200},
                             "amount": {"type": "string", "example": "10.00"}}}}}
review_result = {"type": "object", "properties": {"invoice": record, "warnings": strings}}
reason = {"type": "string", "maxLength": 300, "example": "Checked synthetic original"}
audit_event = {"type": "object", "properties": {
    **{key: {"type": "integer"} for key in ("id", "actor", "invoice")},
    **{key: {"type": "string"} for key in ("actor_name", "action", "previous_state", "new_state", "reason")},
    "timestamp": {"type": "string", "format": "date-time"},
    "changed_fields": strings, "acknowledged": strings,
}}


def workflow_paths():
    review_body = body("application/json", {
        **editable, "confirm": {"type": "boolean", "enum": [True]},
        "accept": {"type": "array", "items": {"type": "string", "enum": [
            "number", "issue_date", "total", "currency", "items"]}}}, ["confirm"])
    review_body["content"]["application/json"]["example"] = {
        "confirm": True, "patient": 1, "provider": 1,
        "accept": ["number", "issue_date", "currency", "total", "items"]}
    routes = {
        "submit": {"post": operation("Submit confirmed draft for Admin decision")},
        "approve": {"post": operation("Admin only · approve after warning checks")},
        "reject": {"post": operation("Admin only · reject for correction",
                   requestBody=body("application/json", {"reason": reason}, ["reason"]))},
        "reopen": {"post": operation("Return rejected invoice to draft")},
        "review": {"get": operation("Inspect metadata and current warnings", review_result),
                   "post": operation("Confirm draft fields and selected candidates", review_result,
                                     requestBody=review_body)},
        "acknowledge": {"post": operation("Acknowledge exact warning list with a reason",
            requestBody=body("application/json", {"warnings": strings, "reason": reason},
                             ["warnings", "reason"]))},
        "audit": {"get": operation("Read chronological history", {"type": "array", "items": audit_event})},
    }
    parameter = {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}
    return {"/api/invoices/{id}/" + name + "/": {"parameters": [parameter], **route}
            for name, route in routes.items()}


def dashboard_paths():
    session = {"type": "object", "properties": {"user": {"type": "object", "nullable": True,
               "properties": {"username": {"type": "string"}, "role": {"enum": ["Admin", "Staff"], "type": "string"}}}}}
    refs = {"type": "object", "properties": {
        name: {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "integer"}, field: {"type": "string"}}}}
        for name, field in [("patients", "reference"), ("providers", "name")]}}
    preview = operation("Read original private PDF")
    preview["responses"]["200"] = {"description": "Inline PDF", "content": {
        "application/pdf": {"schema": {"type": "string", "format": "binary"}}}}
    return {
        "/api/session/": {
            "get": operation("Get current user and CSRF cookie", session, security=[]),
            "post": operation("Sign in with CSRF header", session, security=[], requestBody=body(
                "application/json", {"username": {"type": "string"}, "password": {
                    "type": "string", "format": "password", "writeOnly": True}}, ["username", "password"])),
            "delete": operation("End current session with CSRF header", session)},
        "/api/invoices/summary/": {"get": operation("Counts across all invoices", {
            "type": "object", "properties": {key: {"type": "integer"} for key in Invoice.Status.values}})},
        "/api/invoices/references/": {"get": operation("Patient references and provider names", refs)},
        "/api/invoices/{id}/preview/": {"parameters": [
            {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}],
            "get": preview},
    }


def finance_paths():
    from .finance import MONEY, OPERATIONS

    money = {"type": "string", "example": "1000.00"}
    row = {"type": "object", "properties": {
        **{key: money for key in MONEY},
        **{key: {"type": "string"} for key in ("number", "provider", "issue_date", "currency",
                                               "payment_status", "claim_status")},
        "id": {"type": "integer"}, "claim_id": {"type": "integer", "nullable": True}, "flags": strings}}
    ledger = {"type": "object", "properties": {
        "summary": row, "history": {"type": "array", "items": {"type": "object"}}}}
    command = body("application/json", {
        "kind": {"type": "string", "enum": list(OPERATIONS)}, "reference": {"type": "string"},
        "date": {"type": "string", "format": "date"}, "currency": metadata["currency"],
        "amount": money, "expected": money, "target": {"type": "integer"}, "notes": {"type": "string"},
    }, ["kind", "reference", "date", "currency"])
    command["content"]["application/json"]["example"] = {
        "kind": "payment", "reference": "PAY-A", "date": "2026-10-01", "currency": "EUR", "amount": "1000.00"}
    report = operation("Approved invoice summaries grouped by currency", {
        "type": "object", "properties": {"rows": {"type": "array", "items": row}, "totals": {"type": "object"}}},
        parameters=[{"name": key, "in": "query", "schema": {"type": "string"}} for key in (
            "date_from", "date_to", "provider", "currency", "payment_status", "claim_status", "export")])
    report["responses"]["200"]["content"]["text/csv"] = {"schema": {"type": "string"}}
    return {
        "/api/invoices/reports/": {"get": report},
        "/api/invoices/{id}/finance/": {
            "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}],
            "get": operation("Simulated balances and transaction history", ledger),
            "post": operation("Admin only · record simulated entry", ledger, "201", requestBody=command,
                              description="Use amount for payment, claim and receipt. Claims also need expected. "
                              "Receipts and corrections require target ID. Corrections require notes. "
                              "References are unique per invoice.")},
    }


def schema(request):
    return JsonResponse({
        "openapi": "3.0.3",
        "info": {"title": "MedInvoice", "version": "6.0",
                 "description": "Synthetic data only. Log in at /api/login/ first. "
                                "Writes require X-CSRFToken. PDF limit 5 MiB."},
        "security": [{"session": []}],
        "components": {
            "securitySchemes": {"session": {"type": "apiKey", "in": "cookie", "name": "sessionid"}},
            "schemas": {"ExtractionResult": result_schema, "Invoice": {"type": "object", "properties": {
                **editable, "provider_name": {"type": "string", "nullable": True},
                "patient_reference": {"type": "string", "nullable": True}, "status": {"type": "string", "enum": Invoice.Status.values},
                "reviewed": {"type": "boolean"}, "acknowledged": strings, "id": {"type": "integer"}, "uploaded_by": {"type": "integer"},
                "created_at": {"type": "string", "format": "date-time"},
                "updated_at": {"type": "string", "format": "date-time"},
            }}},
        },
        "paths": {
            **workflow_paths(),
            **dashboard_paths(),
            **finance_paths(),
            "/api/invoices/": {
                "get": operation("List invoices", page, parameters=[
                    {"name": "search", "in": "query", "schema": {"type": "string"}},
                    {"name": "status", "in": "query", "schema": {"type": "string", "enum": Invoice.Status.values}},
                    {"name": "page_size", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 50}},
                    {"name": "page", "in": "query", "schema": {"type": "integer", "minimum": 1}}]),
                "post": operation("Upload synthetic PDF", status="201", requestBody=body(
                    "multipart/form-data", {**metadata, "document": {"type": "string", "format": "binary"}},
                    ["document", "currency"])),
            },
            "/api/invoices/{id}/extraction/": {
                "parameters": [{"name": "id", "in": "path", "required": True,
                                "schema": {"type": "integer"}}],
                "get": operation("Read latest attempt and current duplicate flags", result_ref),
                "post": extraction_post(),
            },
            "/api/invoices/{id}/": {
                "parameters": [{"name": "id", "in": "path", "required": True,
                                "schema": {"type": "integer"}}],
                "get": operation("Inspect invoice"),
                "patch": operation("Edit metadata", requestBody=body("application/json", editable)),
            },
        },
    })
