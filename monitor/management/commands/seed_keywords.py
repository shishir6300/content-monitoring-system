"""
Management command to seed default keywords and run an initial scan.
Usage: python manage.py seed_keywords
"""
from django.core.management.base import BaseCommand
from monitor.models import Keyword
from monitor.services import run_scan


DEFAULT_KEYWORDS = ["python", "django", "automation", "data pipeline"]


class Command(BaseCommand):
    help = "Seed default keywords and run an initial scan against the mock source."

    def handle(self, *args, **options):
        created_count = 0
        for name in DEFAULT_KEYWORDS:
            _, created = Keyword.objects.get_or_create(name=name)
            if created:
                created_count += 1
                self.stdout.write(f"  Created keyword: {name}")
            else:
                self.stdout.write(f"  Already exists:  {name}")

        self.stdout.write(self.style.SUCCESS(f"\nKeywords ready ({created_count} new). Running scan..."))
        stats = run_scan(source="mock")
        self.stdout.write(self.style.SUCCESS(f"Scan complete: {stats}"))
