from django.core.management.base import BaseCommand
from Analytics.reef_insights_svc import sync_city_market_insight, ODISHA_CITY_DEFAULTS


class Command(BaseCommand):
    help = "Syncs property price trends and govt registration benchmarks for cities."

    def add_arguments(self, parser):
        parser.add_argument(
            "--city",
            type=str,
            help="Specific city to sync (e.g. Bhubaneswar)",
        )

    def handle(self, *args, **options):
        target_city = options.get("city")
        if target_city:
            cities = [target_city.strip()]
        else:
            cities = list(ODISHA_CITY_DEFAULTS.keys())

        self.stdout.write(self.style.NOTICE(f"Syncing market insights for {len(cities)} cities..."))

        for city in cities:
            self.stdout.write(f"Syncing {city}...")
            try:
                insight, govt = sync_city_market_insight(city)
                self.stdout.write(
                    self.style.SUCCESS(
                        f"  [OK] {city}: Median asking rate Rs.{insight.median_asking_price_per_sqft}/sqft, "
                        f"Govt rate Rs.{govt.avg_registered_rate_per_sqft}/sqft ({govt.period_label})"
                    )
                )
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"  [ERROR] {city}: {str(e)}"))

        self.stdout.write(self.style.SUCCESS("Market insights sync complete."))
