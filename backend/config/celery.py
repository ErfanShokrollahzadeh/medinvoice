import os
from celery import Celery
# pyrefly: ignore[missing-import]
from celery.signals import setup_logging

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
app = Celery("medinvoice")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@setup_logging.connect
def use_django_logging(**kwargs):
    # Keep the Django allowlist instead of Celery's default task and broker output.
    return None
