from django.conf import settings
from .health import health
from invoices.dashboard import session
from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import include, path
from rest_framework.routers import SimpleRouter

from invoices.views import InvoiceViewSet
from invoices.schema import docs, schema

router = SimpleRouter()
router.register("invoices", InvoiceViewSet)

urlpatterns = [
    path("health/", health),
    path("admin/", admin.site.urls),
    path("api/session/", session),
    path("api/schema/", schema),
    path("api/", include(router.urls)),
]

if settings.LOCAL_DEMO:
    urlpatterns += [
        path("api/docs/", docs),
        path("api/login/", LoginView.as_view(template_name="login.html", next_page="/api/docs/")),
        path("api/logout/", LogoutView.as_view(next_page="/api/login/")),
    ]
