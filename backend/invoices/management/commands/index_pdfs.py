from hashlib import sha256

from django.core.management.base import BaseCommand

from invoices.extraction.worker import MAX_BYTES
from invoices.models import Invoice


class Command(BaseCommand):
    help = "Index Phase 1 originals for duplicate detection without running OCR"

    def handle(self, **options):
        indexed = skipped = 0
        for invoice in Invoice.objects.filter(sha256="").iterator():
            try:
                with invoice.document.open("rb") as source:
                    data = source.read(MAX_BYTES + 1)
            except OSError:
                skipped += 1
                continue
            if len(data) > MAX_BYTES:
                skipped += 1
                continue
            indexed += Invoice.objects.filter(pk=invoice.pk, sha256="").update(
                sha256=sha256(data).hexdigest())
        self.stdout.write(f"Indexed {indexed}, skipped {skipped}")
