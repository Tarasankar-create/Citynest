from datetime import timedelta
from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from Chatbot.models import ChatMessage, ChatSession


class Command(BaseCommand):
    help = "Prune abandoned or empty anonymous chat sessions older than specified days (default: 30)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=30,
            help="Number of days threshold for pruning sessions (default: 30).",
        )
        parser.add_argument(
            "--all-anonymous",
            action="store_true",
            help="Prune all anonymous sessions older than threshold, even if user messages exist.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Perform a dry run without deleting any records from database.",
        )

    def handle(self, *args, **options):
        days = options.get("days", 30)
        all_anon = options.get("all_anonymous", False)
        dry_run = options.get("dry_run", False)

        cutoff = timezone.now() - timedelta(days=days)
        base_qs = ChatSession.objects.filter(
            user__isnull=True,
            created_at__lte=cutoff,
        )

        if all_anon:
            target_qs = base_qs
        else:
            # Filter for sessions that have no messages from 'user'
            user_msg_subquery = ChatMessage.objects.filter(
                session=OuterRef("pk"),
                sender=ChatMessage.SENDER_USER,
            )
            target_qs = base_qs.annotate(
                has_user_msg=Exists(user_msg_subquery)
            ).filter(has_user_msg=False)

        count = target_qs.count()

        if dry_run:
            self.stdout.write(
                self.style.WARNING(
                    f"[DRY RUN] Found {count} anonymous chat session(s) older than {days} days to prune."
                )
            )
            return

        deleted_count, _ = target_qs.delete()
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully pruned {deleted_count} abandoned anonymous chat session(s) older than {days} days."
            )
        )
