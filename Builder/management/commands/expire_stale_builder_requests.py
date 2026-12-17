from django.core.management.base import BaseCommand
from Builder.views import auto_expire_stale_builder_requests


class Command(BaseCommand):
    help = "Auto-expire pending builder agent unit listing requests that have exceeded their 7-day deadline."

    def handle(self, *args, **options):
        expired_count = auto_expire_stale_builder_requests()
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully processed auto-expiry: {expired_count} stale builder agent request(s) deactivated."
            )
        )

