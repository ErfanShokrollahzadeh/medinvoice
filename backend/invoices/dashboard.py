"""Session bridge for the same-origin dashboard. Login itself requires CSRF."""
import json

from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_http_methods
from rest_framework.pagination import PageNumberPagination


class InvoicePagination(PageNumberPagination):
    page_size_query_param = "page_size"
    max_page_size = 50


def reviewer(user):
    return user.is_authenticated and user.is_active and (
        user.is_superuser or user.groups.filter(name="Staff").exists()
    )


@never_cache
@ensure_csrf_cookie
@csrf_protect
@require_http_methods(["GET", "POST", "DELETE"])
def session(request):
    if request.method == "DELETE":
        logout(request)
        return JsonResponse({"user": None})
    user = request.user
    if request.method == "POST":
        try:
            data = json.loads(request.body)
        except ValueError:
            data = None
        if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("username", "password")):
            return JsonResponse({"detail": "Enter username and password."}, status=400)
        user = authenticate(request, username=data["username"], password=data["password"])
        if not user or not reviewer(user):
            return JsonResponse({"detail": "Check your credentials and reviewer access."}, status=403)
        login(request, user)
    if not reviewer(user):
        return JsonResponse({"user": None})
    return JsonResponse({"user": {"username": user.username, "role": "Admin" if user.is_superuser else "Staff"}})
