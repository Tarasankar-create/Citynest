from datetime import datetime
from django.core.management.base import BaseCommand
from django.utils import timezone
from Analytics.services import generate_daily_analytics_snapshot


class Command(BaseCommand):
    help = "Calculates and updates platform daily analytics snapshot for a given date (defaults to today)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            help="Target date in YYYY-MM-DD format. Defaults to today.",
        )

    def handle(self, *args, **options):
        date_str = options.get("date")
        if date_str:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        else:
            target_date = timezone.localdate()

        self.stdout.write(f"Calculating daily analytics snapshot for {target_date}...")
        snapshot = generate_daily_analytics_snapshot(target_date=target_date)
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully saved snapshot for {snapshot.date}: "
                f"Users={snapshot.total_users_count}, "
                f"Listings={snapshot.total_listings_count}, "
                f"Revenue Today=INR {snapshot.revenue_today}, "
                f"Deals Today={snapshot.deals_closed_today}"
            )
        )
