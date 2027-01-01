from time import sleep
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from invoices.extraction.service import recover


class Command(BaseCommand):
    help = "Recover abandoned extractions independently of the broker."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")

    def handle(self, loop, **options):
        while True:
            close_old_connections()
            recover()
            if not loop:
                return
            sleep(15)
