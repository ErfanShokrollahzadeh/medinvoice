from io import BytesIO
from pathlib import Path

from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw, ImageFont

from .seed_demo import demo_pdf

DE = ["Rechnungsnummer: DE-123", "Rechnungsdatum: 15.03.2026",
      "Leistungserbringer: Beispiel Klinik", "Patientenreferenz: SYN-001",
      "Position: Test A | 1.000,00", "Position: Test B | 234,56",
      "Gesamtbetrag: 1.234,56 EUR"]
EN = ["Invoice number: EN-456", "Issue date: 2026-03-15",
      "Provider: Example Clinic A", "Patient reference: SYN-002",
      "Total: USD 1,234.56"]


def scanned():
    image = Image.new("RGB", (1600, 2000), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=54)
    for index, line in enumerate(EN):
        draw.text((100, 100 + index * 100), line, font=font, fill="black")
    output = BytesIO()
    image.save(output, "PDF", resolution=180, quality=95)
    return output.getvalue()


class Command(BaseCommand):
    help = "Write synthetic invoices to a new directory"

    def add_arguments(self, parser):
        parser.add_argument("directory")

    def handle(self, directory, **options):
        folder = Path(directory)
        folder.mkdir()
        for name, data in {
            "german": demo_pdf(DE), "english": demo_pdf(EN), "duplicate": demo_pdf(DE),
            "scan": scanned(), "missing": demo_pdf(EN[:2]),
            "ambiguous": demo_pdf(DE[:-1] + ["Gesamtbetrag: 1.234 EUR"]),
            "malformed": b"%PDF-1.4\nbroken\n%%EOF\n",
        }.items():
            (folder / f"{name}.pdf").write_bytes(data)
