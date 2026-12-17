from django.core.management.base import BaseCommand
from Payments.notifications.tasks import cleanup_stale_payment_orders_task


class Command(BaseCommand):
    help = "Expire pending payment transactions older than a specified number of hours (default: 24h)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours",
            type=int,
            default=24,
            help="Number of hours threshold for stale pending orders (default: 24)",
        )

    def handle(self, *args, **options):
        hours = options["hours"]
        self.stdout.write(f"Scanning for PENDING payments older than {hours} hours...")
        res = cleanup_stale_payment_orders_task(hours_threshold=hours)
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully expired {res['expired_count']} stale payment transactions (cutoff: {res['cutoff']})."
            )
        )
