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
    path("admin/", admin.site.urls),
    path("api/session/", session),
    path("api/login/", LoginView.as_view(template_name="login.html", next_page="/api/docs/")),
    path("api/logout/", LogoutView.as_view(next_page="/api/login/")),
    path("api/docs/", docs),
    path("api/schema/", schema),
    path("api/", include(router.urls)),
]
