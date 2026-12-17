import logging
from django.core.management.base import BaseCommand
from Listings.models import PropertyListing

logger = logging.getLogger(__name__)


def evaluate_popular_properties(threshold: int = 50, dry_run: bool = False):
    """
    Evaluates active approved listings and assigns/demotes the 'Popular' tag
    based on engagement score: views_count + (enquiries * 5) + (wishlists * 3).
    Respects is_popular_manual=True (skips listings locked by an Admin).
    """
    from Enquiry.models import Enquiry
    from WishlistCompare.models import Wishlist

    active_listings = PropertyListing.objects.filter(is_active=True, moderation_status="approved")
    promoted = 0
    demoted = 0
    skipped_manual = 0
    evaluated = 0

    for listing in active_listings:
        if listing.is_popular_manual:
            skipped_manual += 1
            continue

        evaluated += 1
        views = listing.views_count or 0
        enquiries_cnt = Enquiry.objects.filter(listing_id=listing.listing_id).count()
        wishlists_cnt = Wishlist.objects.filter(listing=listing).count()

        engagement_score = views + (enquiries_cnt * 5) + (wishlists_cnt * 3)
        qualifies = (engagement_score >= threshold) or (views >= threshold)

        if qualifies and not listing.is_popular:
            if not dry_run:
                listing.is_popular = True
                listing.save(update_fields=["is_popular", "updated_at"])
            promoted += 1
        elif not qualifies and listing.is_popular:
            if not dry_run:
                listing.is_popular = False
                listing.save(update_fields=["is_popular", "updated_at"])
            demoted += 1

    return {
        "evaluated": evaluated,
        "promoted": promoted,
        "demoted": demoted,
        "skipped_manual": skipped_manual,
    }


class Command(BaseCommand):
    help = "Evaluates property listings engagement metrics and assigns or demotes the 'Popular' badge."

    def add_arguments(self, parser):
        parser.add_argument(
            "--threshold",
            type=int,
            default=50,
            help="Minimum engagement score (views + enquiries*5 + wishlists*3) required for popular badge (default: 50).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simulate the evaluation without saving changes to the database.",
        )

    def handle(self, *args, **options):
        threshold = options.get("threshold", 50)
        dry_run = options.get("dry_run", False)

        self.stdout.write(self.style.NOTICE(f"Evaluating popular properties (threshold={threshold}, dry_run={dry_run})..."))
        results = evaluate_popular_properties(threshold=threshold, dry_run=dry_run)

        self.stdout.write(
            self.style.SUCCESS(
                f"Evaluation finished: {results['evaluated']} evaluated, "
                f"{results['promoted']} promoted, {results['demoted']} demoted, "
                f"{results['skipped_manual']} admin-locked skipped."
            )
        )
