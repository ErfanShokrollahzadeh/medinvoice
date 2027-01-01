from django.conf import settings
from hashlib import sha256
from decimal import Decimal
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from django.db import transaction
from invoices.models import Invoice, Patient, Provider, record


def demo_pdf(lines=None):
    """Build a small single-page synthetic fixture without a PDF dependency."""
    stream = b"BT /F1 16 Tf 60 700 Td (Synthetic DEMO-001 USD 42.50) Tj ET"
    if lines:
        stream = b"BT /F1 14 Tf 50 730 Td 26 TL " + b" T* ".join(
            b"(" + line.encode("ascii") + b") Tj" for line in lines) + b" ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n" % index + obj + b"\nendobj\n"
    start = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n"
    for offset in offsets:
        pdf += b"%010d 00000 n \n" % offset
    return pdf + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start


class Command(BaseCommand):
    help = "Create synthetic records and a demo_staff reviewer."

    def add_arguments(self, parser):
        parser.add_argument("--noinput", action="store_true")
        parser.add_argument("--export", help="Write a new synthetic sample PDF")

    def handle(self, *args, **options):
        if not settings.LOCAL_DEMO:
            raise CommandError("Demo accounts disabled in deployment settings.")
        User = get_user_model()
        user, created = User.objects.get_or_create(username="demo_staff")
        group, _ = Group.objects.get_or_create(name="Staff")
        if created:
            user.set_unusable_password()
            user.save()
            user.groups.add(group)
        elif not user.groups.filter(pk=group.pk).exists():
            raise CommandError("Existing demo_staff account is not a reviewer.")
        if not user.has_usable_password() and not options["noinput"]:
            password = getpass("New demo_staff password: ")
            try:
                validate_password(password, user)
            except ValidationError as exc:
                raise CommandError(" ".join(exc.messages)) from exc
            user.set_password(password)
            user.save()
        patient, _ = Patient.objects.get_or_create(
            reference="SYN-001", defaults={"display_name": "Synthetic Patient A"})
        Provider.objects.get_or_create(name="Beispiel Klinik")
        provider, _ = Provider.objects.get_or_create(name="Example Clinic A")
        if not Invoice.objects.filter(uploaded_by=user).exists():
            with transaction.atomic():
                invoice = Invoice.objects.create(uploaded_by=user, patient=patient, provider=provider,
                                   sha256=sha256(demo_pdf()).hexdigest(),
                                   document=ContentFile(demo_pdf(), name="demo.pdf"),
                                   number="DEMO-001", total=Decimal("42.50"), currency="USD")
                record(invoice, user, "create", previous="")
        if options["export"]:
            with open(options["export"], "xb") as output:
                output.write(demo_pdf())
        self.stdout.write(f"Synthetic patient={patient.pk}, provider={provider.pk}")
