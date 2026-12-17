import logging
from django.core.management.base import BaseCommand
from Subscriptions.tasks import sweep_subscription_expiries_and_reminders_task

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = "Sweeps past-due active subscriptions to EXPIRED, sends 7d/3d/1d expiry reminders, and deactivates expired properties."

    def handle(self, *args, **options):
        self.stdout.write("Running subscription expiry sweep and reminder dispatch...")
        summary = sweep_subscription_expiries_and_reminders_task()
        by_role = summary.get("reminders_by_role", {})
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully completed:\n"
                f" - {summary['expired_count']} subscriptions expired\n"
                f" - {summary['reminders_sent']} reminders sent "
                f"(Agents: {by_role.get('AGENT', 0)}, Builders: {by_role.get('BUILDER', 0)}, "
                f"Providers: {by_role.get('SERVICE_PROVIDER', 0)}, Owners: {by_role.get('OWNER', 0)})\n"
                f" - {summary['listings_deactivated']} expired property listings deactivated\n"
                f" - {summary.get('service_listings_expired', 0)} provider service listings expired\n"
                f" - {summary.get('boosts_demoted', 0)} property top boosts demoted\n"
                f" - {summary.get('service_boosts_demoted', 0)} service top boosts demoted."
            )
        )
