from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


@never_cache
@require_GET
def health(request):
    checks = {"web": True, "database": False}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            checks["database"] = cursor.fetchone()[0] == 1
    except Exception:
        pass
    if request.GET.get("full") == "1":
        checks.update(redis=False, worker=False)
        try:
            from redis import Redis
            from .celery import app
            with Redis.from_url(settings.CELERY_BROKER_URL, socket_timeout=1,
                                socket_connect_timeout=1) as broker:
                checks["redis"] = broker.ping()
            checks["worker"] = bool(app.control.ping(timeout=1))
        except Exception:
            pass
    return JsonResponse(checks, status=200 if all(checks.values()) else 503)
