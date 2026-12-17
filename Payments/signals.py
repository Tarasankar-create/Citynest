import logging
from django.db.models import Q
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone

from .models import PaymentTransaction, PaymentStatus, PaymentPurpose
from .notifications.services import _is_redis_available, dispatch_payment_notifications

logger = logging.getLogger(__name__)


def _safe_dispatch(event_type: str, txn_pk: int):
    if _is_redis_available():
        try:
            from .notifications.tasks import dispatch_payment_notifications_task
            dispatch_payment_notifications_task.delay(event_type, txn_pk)
            return
        except Exception:
            pass
    dispatch_payment_notifications(event_type, txn_pk)


def fulfill_service(txn: PaymentTransaction):
    """Automatically activates or marks the corresponding entity paid."""
    if txn.is_fulfilled:
        return

    try:
        if txn.purpose == PaymentPurpose.RENT_AGREEMENT and txn.reference_id:
            from ValueAddedServices.models import RentAgreementRequest, RentAgreementStatus
            RentAgreementRequest.objects.filter(pk=txn.reference_id).update(
                status=RentAgreementStatus.IN_PROGRESS
            )
            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif txn.purpose == PaymentPurpose.LISTING_VERIFICATION and txn.reference_id:
            from Listings.models import PropertyListing
            listing = PropertyListing.objects.filter(listing_id=txn.reference_id).first()
            if listing:
                listing.verification_fee_paid = True
                if listing.verification_status in ("unverified", "", "pending_inspection"):
                    listing.verification_status = "pending"
                listing.save(update_fields=["verification_fee_paid", "verification_status", "updated_at"])
                try:
                    from LoginAccess.models import Admin, InAppNotification, NotificationType
                    owner = Admin.objects.filter(user_id=listing.user).first()
                    if owner:
                        InAppNotification.send_notification(
                            recipient=owner,
                            title="Verification Payment Received - Book Inspection Slot",
                            message=f"Your verification payment for listing '{listing.listing_title}' has been received. Please select an on-site inspection slot.",
                            notification_type=NotificationType.PAYMENT,
                            action_url=f"/owner/properties/{listing.listing_id}/book-inspection-slot",
                        )
                except Exception as notif_err:
                    logger.warning("Owner slot invitation notification failed: %s", notif_err)
            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif txn.purpose == PaymentPurpose.BANNER_AD and txn.reference_id:
            from ContentManagement.models import BannerCampaign
            BannerCampaign.objects.filter(pk=txn.reference_id).update(
                is_active=True
            )
            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif (
            (txn.reference_id and str(txn.reference_id).startswith("SRV-LST"))
            or (txn.gateway_response and isinstance(txn.gateway_response, dict) and txn.gateway_response.get("type") == "venue_listing_fee")
        ):
            from ServiceProvider.models import ProviderServiceListing, ListingPaymentStatus, ServiceListingStatus
            from Listings.utils import calculate_end_of_day_expiry
            listing_ref = str(txn.reference_id or "")
            listing = ProviderServiceListing.objects.filter(
                Q(listing_id=listing_ref) | Q(payment_link_id=txn.gateway_order_id)
            ).first()
            if listing:
                now = timezone.now()
                duration_days = listing.listing_duration_days or 30
                listing.payment_status = ListingPaymentStatus.PAID
                listing.requires_payment = False
                update_fields = ["payment_status", "requires_payment", "updated_at"]

                # If listing was approved by admin, payment immediately makes it active and live
                if listing.status == ServiceListingStatus.APPROVED:
                    listing.status = ServiceListingStatus.ACTIVE
                    listing.is_active = True
                    if not listing.expires_at or listing.expires_at <= now:
                        listing.expires_at = calculate_end_of_day_expiry(now, duration_days)
                    update_fields.extend(["status", "is_active", "expires_at"])
                elif listing.status == ServiceListingStatus.ACTIVE:
                    listing.is_active = True
                    if not listing.expires_at or listing.expires_at <= now:
                        listing.expires_at = calculate_end_of_day_expiry(now, duration_days)
                    update_fields.extend(["is_active", "expires_at"])

                listing.save(update_fields=update_fields)

                if listing.provider and not listing.provider.is_active:
                    listing.provider.is_active = True
                    listing.provider.save(update_fields=["is_active"])

                try:
                    from LoginAccess.models import InAppNotification, NotificationType
                    if listing.user:
                        is_now_live = (listing.status == ServiceListingStatus.ACTIVE)
                        title = "Venue Listing is Live! 🌟" if is_now_live else "Venue Payment Confirmed! 💳"
                        msg = (
                            f"Payment for your venue listing '{listing.title or listing.business_name}' was verified. Your listing is now LIVE on CityNest!"
                            if is_now_live else
                            f"Payment for your venue listing '{listing.title or listing.business_name}' was verified."
                        )
                        InAppNotification.send_notification(
                            recipient=listing.user,
                            title=title,
                            message=msg,
                            notification_type=NotificationType.APPROVAL,
                            action_url=f"/service-provider/service-listings",
                        )
                except Exception as notif_err:
                    logger.warning("Venue listing payment notification failed: %s", notif_err)

            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif (
            txn.purpose == getattr(PaymentPurpose, "PROPERTY_BOOST", "PROPERTY_BOOST")
            or (txn.reference_id and (str(txn.reference_id).startswith("BOOST_") or "Boost" in (txn.description or "")))
        ):
            from Listings.models import PropertyListing
            from datetime import timedelta
            import re
            from decimal import Decimal

            clean_lid = str(txn.reference_id or "").replace("BOOST_", "")
            listing = PropertyListing.objects.filter(listing_id=clean_lid).first()
            if not listing and txn.reference_id:
                listing = PropertyListing.objects.filter(listing_id=str(txn.reference_id)).first()

            if listing:
                match = re.search(r"\((\d+)\s*Days", txn.description or "")
                duration_days = int(match.group(1)) if match else 7
                now = timezone.now()
                base_time = listing.featured_until if (listing.is_featured and listing.featured_until and listing.featured_until > now) else now
                boost_until = base_time + timedelta(days=duration_days)
                listing.is_featured = True
                listing.featured_until = boost_until
                listing.featured_at = now
                listing.featured_fee_paid = Decimal(str(listing.featured_fee_paid or 0)) + Decimal(str(txn.amount or txn.total_amount or 0))
                listing.save(update_fields=["is_featured", "featured_until", "featured_at", "featured_fee_paid", "updated_at"])

                try:
                    from LoginAccess.models import Admin, InAppNotification, NotificationType
                    owner = Admin.objects.filter(user_id=listing.user).first() or txn.user
                    if owner:
                        InAppNotification.send_notification(
                            recipient=owner,
                            title="Property Boost Activated! ⭐",
                            message=f"Your listing '{listing.listing_title}' is now boosted and showing at the top of search results for {duration_days} days!",
                            notification_type=NotificationType.PAYMENT,
                            action_url=f"/properties/{listing.listing_id}",
                        )
                except Exception as notif_err:
                    logger.warning("Boost notification failed in fulfill_service: %s", notif_err)

            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif (
            txn.purpose == getattr(PaymentPurpose, "SERVICE_BOOST", "SERVICE_BOOST")
            or (txn.reference_id and str(txn.reference_id).startswith("SRV_BOOST_"))
        ):
            from ServiceProvider.models import ProviderServiceListing
            from datetime import timedelta
            import re
            from decimal import Decimal

            clean_lid = str(txn.reference_id or "").replace("SRV_BOOST_", "")
            listing = ProviderServiceListing.objects.filter(listing_id=clean_lid).first()
            if not listing and txn.reference_id:
                listing = ProviderServiceListing.objects.filter(listing_id=str(txn.reference_id)).first()

            if listing:
                match = re.search(r"\((\d+)\s*Days", txn.description or "")
                duration_days = int(match.group(1)) if match else 7
                now = timezone.now()
                base_time = listing.featured_until if (listing.is_featured and listing.featured_until and listing.featured_until > now) else now
                boost_until = base_time + timedelta(days=duration_days)
                listing.is_featured = True
                listing.featured_until = boost_until
                listing.featured_at = now
                listing.featured_fee_paid = Decimal(str(listing.featured_fee_paid or 0)) + Decimal(str(txn.amount or txn.total_amount or 0))
                fields_to_update = ["is_featured", "featured_until", "featured_at", "featured_fee_paid", "updated_at"]
                if not listing.expires_at or listing.expires_at < boost_until:
                    listing.expires_at = boost_until
                    fields_to_update.append("expires_at")
                if listing.status != "active":
                    listing.status = "active"
                    fields_to_update.append("status")
                listing.save(update_fields=fields_to_update)

                try:
                    from LoginAccess.models import InAppNotification, NotificationType
                    recipient = listing.user or txn.user
                    if recipient:
                        InAppNotification.send_notification(
                            recipient=recipient,
                            title="Service Listing Boost Activated! ⭐",
                            message=f"Your service listing '{listing.title}' is now boosted and showing at the top of search results for {duration_days} days!",
                            notification_type=NotificationType.PAYMENT,
                            action_url=f"/services/{listing.listing_id}",
                        )
                except Exception as notif_err:
                    logger.warning("Service boost notification failed in fulfill_service: %s", notif_err)

            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif (
            txn.purpose == getattr(PaymentPurpose, "SP_PROFILE_BOOST", "SP_PROFILE_BOOST")
            or (txn.reference_id and str(txn.reference_id).startswith("SP_PROFILE_BOOST_"))
        ):
            from ServiceProvider.models import ServiceProviderProfile
            from datetime import timedelta
            import re
            from decimal import Decimal

            clean_pid = str(txn.reference_id or "").replace("SP_PROFILE_BOOST_", "")
            profile = None
            if clean_pid.isdigit():
                profile = ServiceProviderProfile.objects.filter(id=int(clean_pid)).first()
            if not profile and txn.user:
                profile = ServiceProviderProfile.objects.filter(user=txn.user).first()

            if profile:
                match = re.search(r"\((\d+)\s*Days", txn.description or "")
                duration_days = int(match.group(1)) if match else 7
                now = timezone.now()
                base_time = profile.featured_until if (profile.is_featured and profile.featured_until and profile.featured_until > now) else now
                boost_until = base_time + timedelta(days=duration_days)
                profile.is_featured = True
                profile.featured_until = boost_until
                profile.featured_at = now
                profile.featured_fee_paid = Decimal(str(profile.featured_fee_paid or 0)) + Decimal(str(txn.amount or txn.total_amount or 0))
                profile.save(update_fields=["is_featured", "featured_until", "featured_at", "featured_fee_paid", "updated_at"])

                try:
                    from LoginAccess.models import InAppNotification, NotificationType
                    recipient = profile.user or txn.user
                    if recipient:
                        InAppNotification.send_notification(
                            recipient=recipient,
                            title="Provider Profile Boost Activated! ⭐",
                            message=f"Your profile '{profile.business_name}' is now featured at the top of the Service Provider directory for {duration_days} days!",
                            notification_type=NotificationType.PAYMENT,
                            action_url=f"/services/providers/{profile.id}",
                        )
                except Exception as notif_err:
                    logger.warning("Profile boost notification failed in fulfill_service: %s", notif_err)

            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif txn.reference_id and (str(txn.reference_id).startswith("REQ") or str(txn.reference_id).startswith("PR-")):
            from Listings.models import PropertyRequest
            req = PropertyRequest.objects.filter(request_id=txn.reference_id).first()
            if req:
                req.payment_status = "paid"
                req.status = "approved"
                req.amount_paid = txn.total_amount
                req.requires_payment = False

                hist = list(req.payment_requests_history or [])
                if hist and isinstance(hist[-1], dict) and hist[-1].get("status") == "pending":
                    hist[-1]["status"] = "paid"
                    hist[-1]["paid_at"] = timezone.now().isoformat()
                    hist[-1]["payment_id"] = txn.gateway_payment_id or ""
                    req.payment_requests_history = hist

                req.save(update_fields=["payment_status", "status", "amount_paid", "payment_requests_history", "requires_payment", "updated_at"])

                # If request has a linked subscription plan and user, align subscription dates with publication_date
                if req.plan and req.user:
                    from Subscriptions.models import UserSubscription, SubscriptionStatus, BillingCycle
                    from datetime import datetime, time, timedelta
                    days = req.plan.duration_days or 30
                    today_d = timezone.localdate()
                    if req.publication_date and req.publication_date > today_d:
                        sub_start = timezone.make_aware(datetime.combine(req.publication_date, time.min))
                    else:
                        sub_start = timezone.now()
                    sub_expires = (
                        None
                        if getattr(req.plan, "billing_cycle", None) == BillingCycle.LIFETIME
                        else sub_start + timedelta(days=days)
                    )
                    UserSubscription.objects.create(
                        user=req.user,
                        plan=req.plan,
                        started_at=sub_start,
                        expires_at=sub_expires,
                        status=SubscriptionStatus.ACTIVE,
                    )

                # Release 15-minute checkout hold and auto-schedule banner on calendar slot
                try:
                    from ContentManagement.queue_services import release_slot_checkout_hold
                    from Listings.views import auto_schedule_banner_campaign
                    release_slot_checkout_hold(req.request_id)
                    auto_schedule_banner_campaign(req)
                except Exception as sched_err:
                    logger.warning("Fulfill_service auto-scheduling failed for %s: %s", req.request_id, sched_err)

                # Send high-priority notification to Admins: payment received, banner scheduled
                try:
                    from LoginAccess.models import Admin, InAppNotification, NotificationType, UserRoles
                    admin_users = Admin.objects.filter(is_active=True).filter(
                        Q(is_admin=True) | Q(is_superuser=True) | Q(role=UserRoles.ADMIN)
                    )
                    submitter = req.submitter_name or (req.user.name if req.user else "User")
                    for adm in admin_users:
                        InAppNotification.send_notification(
                            recipient=adm,
                            title="Ad Request Payment Received & Scheduled",
                            message=f"Payment of ₹{req.amount_paid} received for Ad Request #{req.request_id} ({req.title or req.post_type}) from {submitter}. Scheduled on calendar.",
                            notification_type=NotificationType.PAYMENT,
                            action_url=f"/admin/banners?request_id={req.request_id}",
                        )
                except Exception as notif_err:
                    logger.warning("Admin notification for ad request payment failed: %s", notif_err)

                # Send confirmation notification to Advertiser
                try:
                    target_u = req.user
                    if not target_u and req.submitter_email:
                        from LoginAccess.models import Admin
                        target_u = Admin.objects.filter(email__iexact=req.submitter_email).first()
                    if target_u:
                        from LoginAccess.models import InAppNotification, NotificationType
                        start_txt = req.publication_date.strftime('%d %b %Y') if req.publication_date else "booked date"
                        InAppNotification.send_notification(
                            recipient=target_u,
                            title="Payment Confirmed & Ad Scheduled! 📅",
                            message=f"Your payment of ₹{req.amount_paid} for advertisement '{req.title or req.post_type}' has been confirmed! Your campaign is scheduled on the platform calendar starting {start_txt}.",
                            notification_type=NotificationType.PAYMENT,
                            action_url="/my-ads",
                        )
                except Exception as notif_err:
                    logger.warning("Advertiser payment confirmation notification failed: %s", notif_err)

            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif txn.reference_id and str(txn.reference_id).startswith("RNW_PRJ_"):
            # Builder project renewal fulfillment
            from Builder.models import BuilderProject
            from Subscriptions.models import SubscriptionPlan
            from Listings.utils import calculate_end_of_day_expiry
            from datetime import timedelta
            parts = str(txn.reference_id).split("_")
            # Format: RNW_PRJ_<project_id>_<plan_id>
            project_id = parts[2] if len(parts) >= 3 else None
            plan_id = parts[3] if len(parts) >= 4 and parts[3].isdigit() else None
            project = None
            if project_id:
                project = BuilderProject.objects.filter(
                    Q(project_id__iexact=project_id) | Q(slug__iexact=project_id)
                ).first()
            if project:
                plan = SubscriptionPlan.objects.filter(pk=plan_id).first() if plan_id else project.selected_plan
                r_days = (plan.duration_days or plan.listing_duration_days) if plan else 30
                now = timezone.now()
                base_date = project.expires_at if (project.expires_at and project.expires_at > now) else now
                project.expires_at = calculate_end_of_day_expiry(base_date, r_days)
                project.is_active = True
                project.payment_status = "paid"
                update_flds = ["expires_at", "is_active", "payment_status", "updated_at"]
                if plan:
                    project.selected_plan = plan
                    project.selected_plan_name = plan.name
                    project.selected_plan_price = txn.amount or plan.price
                    update_flds.extend(["selected_plan", "selected_plan_name", "selected_plan_price"])
                project.save(update_fields=update_flds)

                try:
                    from LoginAccess.models import InAppNotification, NotificationType
                    if project.builder:
                        is_ba = (getattr(project.builder, "role", "") == "BUILDER_AGENT")
                        action_url = f"/builder-agent/projects/{project.project_id}" if is_ba else f"/builder/projects/{project.project_id}"
                        InAppNotification.send_notification(
                            recipient=project.builder,
                            title="Project Renewal Confirmed! 🌟",
                            message=f"Payment received! Project '{project.project_name}' has been renewed until {project.expires_at.strftime('%Y-%m-%d')}.",
                            notification_type=NotificationType.PAYMENT,
                            action_url=action_url,
                        )
                except Exception as notif_err:
                    logger.warning("Project renewal notification in fulfill_service failed: %s", notif_err)

            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif txn.reference_id and str(txn.reference_id).startswith("RNW_"):
            # Property listing renewal fulfillment
            from Listings.models import PropertyListing
            from Subscriptions.models import SubscriptionPlan
            from Listings.utils import calculate_end_of_day_expiry
            from datetime import timedelta
            parts = str(txn.reference_id).split("_")
            # Format: RNW_<listing_id>_<plan_id>
            listing_id = parts[1] if len(parts) >= 2 else None
            plan_id = parts[2] if len(parts) >= 3 and parts[2].isdigit() else None
            listing = None
            if listing_id:
                listing = PropertyListing.objects.filter(listing_id=listing_id).first()
            if listing:
                plan = SubscriptionPlan.objects.filter(pk=plan_id).first() if plan_id else listing.selected_plan
                r_days = (plan.listing_duration_days or plan.duration_days) if plan else 30
                now = timezone.now()
                base_date = listing.expires_at if (listing.expires_at and listing.expires_at > now) else now
                listing.expires_at = calculate_end_of_day_expiry(base_date, r_days)
                listing.is_active = True
                update_flds = ["expires_at", "is_active", "updated_at"]
                if plan:
                    listing.selected_plan = plan
                    listing.selected_plan_name = plan.name
                    listing.selected_plan_price = txn.amount or plan.price
                    update_flds.extend(["selected_plan", "selected_plan_name", "selected_plan_price"])
                listing.save(update_fields=update_flds)

                try:
                    from LoginAccess.models import Admin, InAppNotification, NotificationType
                    owner = Admin.objects.filter(user_id=listing.user).first() or txn.user
                    if owner:
                        is_ba = (getattr(owner, "role", "") == "BUILDER_AGENT")
                        if is_ba:
                            action_url = f"/builder-agent/project-units/{listing.listing_id}" if getattr(listing, "builder_project", None) else f"/builder-agent/properties/{listing.listing_id}"
                        else:
                            action_url = f"/listings/{listing.listing_id}"
                        InAppNotification.send_notification(
                            recipient=owner,
                            title="Listing Renewal Confirmed! 🌟",
                            message=f"Payment received! Listing '{listing.listing_title}' has been renewed until {listing.expires_at.strftime('%Y-%m-%d')}.",
                            notification_type=NotificationType.PAYMENT,
                            action_url=action_url,
                        )
                except Exception as notif_err:
                    logger.warning("Listing renewal notification in fulfill_service failed: %s", notif_err)

            txn.is_fulfilled = True
            txn.save(update_fields=["is_fulfilled"])

        elif txn.purpose == PaymentPurpose.SUBSCRIPTION:
            from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus, BillingCycle
            from Subscriptions.services import get_role_plan_filter
            from LoginAccess.models import PlanTypes, PaymentStatus as UserPaymentStatus
            from datetime import timedelta

            # 1. Check if a UserSubscription matching this transaction is ALREADY ACTIVE (e.g. activated by verify_razorpay_payment or webhook)
            search_ids = [s for s in [txn.gateway_order_id, txn.reference_id, txn.gateway_payment_id] if s]
            existing_active = UserSubscription.objects.select_related("plan").filter(
                user=txn.user,
                status=SubscriptionStatus.ACTIVE,
            ).filter(
                Q(payment_link_id__in=search_ids) |
                Q(razorpay_order_id__in=search_ids) |
                Q(razorpay_payment_id__in=search_ids)
            ).order_by("-id").first()

            if existing_active:
                # Subscription was already fulfilled/activated! Preserve it and do not cancel.
                if txn.gateway_payment_id and not existing_active.razorpay_payment_id:
                    existing_active.razorpay_payment_id = txn.gateway_payment_id
                    existing_active.save(update_fields=["razorpay_payment_id"])

                user = txn.user
                is_paid = (existing_active.plan and existing_active.plan.price > 0) or (txn.total_amount and txn.total_amount > 0)
                user.payment_status = UserPaymentStatus.PAID if is_paid else UserPaymentStatus.NOT_REQUIRED
                user.plan_type = PlanTypes.PAID if is_paid else PlanTypes.FREE
                user.is_active = True
                user.payment_link = ""
                user.payment_link_id = ""
                user.save(update_fields=["payment_status", "plan_type", "is_active", "payment_link", "payment_link_id"])
                if hasattr(user, "_resolved_subscription_info"):
                    try:
                        delattr(user, "_resolved_subscription_info")
                        delattr(user, "_resolved_sub_cache_key")
                    except Exception:
                        pass
                txn.is_fulfilled = True
                txn.save(update_fields=["is_fulfilled"])
                return

            plan = None
            if txn.reference_id and str(txn.reference_id).isdigit():
                plan = SubscriptionPlan.objects.filter(pk=int(txn.reference_id)).first()

            if not plan and search_ids:
                matched_sub = UserSubscription.objects.select_related("plan").filter(
                    user=txn.user
                ).filter(
                    Q(payment_link_id__in=search_ids) |
                    Q(razorpay_order_id__in=search_ids)
                ).order_by("-id").first()
                if matched_sub and matched_sub.plan:
                    plan = matched_sub.plan

            if not plan:
                pending_sub = UserSubscription.objects.select_related("plan").filter(
                    user=txn.user,
                    status=SubscriptionStatus.PENDING_PAYMENT,
                ).first()
                if pending_sub and pending_sub.plan:
                    plan = pending_sub.plan

            if not plan:
                user_role = get_role_plan_filter(getattr(txn.user, "role", None))
                # Match by total amount paid if possible
                if txn.total_amount and txn.total_amount > 0:
                    plan = SubscriptionPlan.objects.filter(
                        role_type=user_role,
                        price=txn.total_amount,
                        is_active=True,
                    ).first()
                    if not plan:
                        plan = SubscriptionPlan.objects.filter(
                            role_type=user_role,
                            price__gt=0,
                            is_active=True,
                        ).first()
                else:
                    plan = SubscriptionPlan.objects.filter(role_type=user_role, is_active=True).first()

            if plan:
                existing_sub = UserSubscription.objects.filter(
                    user=txn.user,
                    status=SubscriptionStatus.ACTIVE,
                    plan=plan,
                ).filter(
                    Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
                ).first()

                days = plan.duration_days or 30
                if existing_sub and existing_sub.expires_at:
                    sub_expires = existing_sub.expires_at + timedelta(days=days)
                elif plan.billing_cycle == BillingCycle.LIFETIME:
                    sub_expires = None
                else:
                    sub_expires = timezone.now() + timedelta(days=days)

                for asub in UserSubscription.objects.filter(
                    user=txn.user,
                    status__in=[SubscriptionStatus.ACTIVE, SubscriptionStatus.PENDING_PAYMENT]
                ):
                    asub.status = SubscriptionStatus.CANCELLED
                    asub.save(update_fields=["status", "updated_at"])
                sub = UserSubscription.objects.create(
                    user=txn.user,
                    plan=plan,
                    started_at=timezone.now(),
                    expires_at=sub_expires,
                    status=SubscriptionStatus.ACTIVE,
                    razorpay_order_id=txn.gateway_order_id,
                    razorpay_payment_id=txn.gateway_payment_id,
                )
                user = txn.user
                is_paid = plan.price > 0 or (txn.total_amount and txn.total_amount > 0)
                user.plan_type = PlanTypes.PAID if is_paid else PlanTypes.FREE
                user.payment_status = UserPaymentStatus.PAID if is_paid else UserPaymentStatus.NOT_REQUIRED
                user.is_active = True
                user.payment_link = ""
                user.payment_link_id = ""
                user.razorpay_order_id = txn.gateway_order_id
                user.razorpay_payment_id = txn.gateway_payment_id
                user.plan_started_at = sub.started_at
                user.subscription_ends_at = sub.expires_at
                user.save(update_fields=[
                    "plan_type",
                    "payment_status",
                    "is_active",
                    "payment_link",
                    "payment_link_id",
                    "razorpay_order_id",
                    "razorpay_payment_id",
                    "plan_started_at",
                    "subscription_ends_at",
                ])
                if hasattr(user, "_resolved_subscription_info"):
                    try:
                        delattr(user, "_resolved_subscription_info")
                        delattr(user, "_resolved_sub_cache_key")
                    except Exception:
                        pass

                reveals = sub.effective_max_contact_reveals or 0
                if reveals > 0:
                    from Enquiry.models import ContactRevealCredit
                    credit, created = ContactRevealCredit.objects.get_or_create(
                        buyer=txn.user,
                        defaults={"credits_total": reveals, "credits_used": 0},
                    )
                    if not created:
                        credit.credits_total += reveals
                        credit.save(update_fields=["credits_total", "updated_at"])

                # Auto-publish and approve any property listings waiting on this subscription/plan payment
                try:
                    from Listings.models import PropertyListing
                    from Listings.utils import calculate_end_of_day_expiry
                    now_ts = timezone.now()

                    # Target specific listing if reference_id matches "LST_<listing_id>_<plan_id>"
                    target_listing_id = None
                    if txn.reference_id:
                        raw_ref = str(txn.reference_id).strip()
                        if raw_ref.startswith("LST_"):
                            candidate = raw_ref[4:]  # strip leading "LST_"
                            if PropertyListing.objects.filter(listing_id=candidate).exists():
                                target_listing_id = candidate
                            elif "_" in candidate:
                                candidate_id = candidate.rsplit("_", 1)[0]
                                if PropertyListing.objects.filter(listing_id=candidate_id).exists():
                                    target_listing_id = candidate_id
                        elif PropertyListing.objects.filter(listing_id=raw_ref).exists():
                            target_listing_id = raw_ref

                    if not target_listing_id and txn.gateway_payment_id:
                        target_listing_id = PropertyListing.objects.filter(
                            payment_link_id=txn.gateway_payment_id
                        ).values_list("listing_id", flat=True).first()

                    if target_listing_id:
                        pending_listings = PropertyListing.objects.filter(
                            listing_id=target_listing_id,
                        ).filter(
                            Q(payment_link_id=txn.gateway_payment_id)
                            | Q(requires_payment=True, payment_status="pending")
                            | Q(payment_status="pending")
                            | Q(is_active=False)
                        )
                    else:
                        # General subscription pack: only activate up to available quota
                        from Subscriptions.services import get_user_remaining_listing_slots
                        slot_info = get_user_remaining_listing_slots(user)
                        slots_avail = slot_info.get("slots_remaining", 1) if slot_info.get("has_quota") else (sub.effective_max_listings or 1)
                        if slots_avail == 999:
                            slots_avail = 100
                        pending_listings = list(PropertyListing.objects.filter(
                            user=user.user_id,
                        ).filter(
                            Q(payment_link_id=txn.gateway_payment_id)
                            | Q(requires_payment=True, payment_status="pending")
                            | Q(payment_status="pending")
                        )[:slots_avail])

                    listing_duration = plan.listing_duration_days or 60
                    for plisting in pending_listings:
                        # Idempotency guard: do not re-fulfill an already paid active listing
                        if plisting.payment_status == "paid" and plisting.is_active:
                            continue
                        plisting.user_subscription = sub
                        plisting.payment_status = "paid" if plan.price > 0 else "not_required"
                        plisting.requires_payment = False
                        flds = ["user_subscription", "payment_status", "requires_payment", "updated_at"]
                        if plisting.moderation_status == "approved":
                            plisting.is_active = True
                            if not plisting.expires_at or plisting.expires_at <= now_ts:
                                plisting.expires_at = calculate_end_of_day_expiry(now_ts, listing_duration)
                            flds.extend(["is_active", "expires_at"])
                        plisting.save(update_fields=flds)
                except Exception as pl_err:
                    logger.warning("Failed to auto-activate pending property listing: %s", pl_err)

                # Auto-publish and activate any service provider listings waiting on this subscription/plan payment
                try:
                    from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
                    now_ts = timezone.now()
                    pending_srv_listings = ProviderServiceListing.objects.filter(
                        user=user,
                    ).filter(
                        Q(payment_link_id=txn.gateway_payment_id)
                        | Q(requires_payment=True)
                        | Q(payment_status="pending")
                    )
                    srv_duration = plan.listing_duration_days or plan.duration_days or 30
                    for slisting in pending_srv_listings:
                        slisting.user_subscription = sub
                        slisting.payment_status = "paid" if plan.price > 0 else "not_required"
                        slisting.requires_payment = False
                        slisting.listing_duration_days = srv_duration
                        flds = ["user_subscription", "payment_status", "requires_payment", "listing_duration_days", "updated_at"]
                        if slisting.status == ServiceListingStatus.APPROVED:
                            slisting.status = ServiceListingStatus.ACTIVE
                            slisting.is_active = True
                            if not slisting.expires_at or slisting.expires_at <= now_ts:
                                slisting.expires_at = calculate_end_of_day_expiry(now_ts, srv_duration)
                            flds.extend(["status", "is_active", "expires_at"])
                        slisting.save(update_fields=flds)

                        if slisting.provider and not slisting.provider.is_active:
                            slisting.provider.is_active = True
                            slisting.provider.save(update_fields=["is_active"])
                except Exception as srv_err:
                    logger.warning("Failed to auto-activate pending service listing: %s", srv_err)

                # Auto-publish and activate any builder projects waiting on this subscription/plan payment
                try:
                    from Builder.models import BuilderProject
                    from Listings.utils import calculate_end_of_day_expiry
                    from Builder.tasks import send_builder_notification_task, _safe_delay
                    now_ts = timezone.now()

                    target_project_id = None
                    if txn.reference_id:
                        raw_ref = str(txn.reference_id).strip()
                        if raw_ref.startswith("PRJ") or raw_ref.startswith("proj_"):
                            candidate = raw_ref
                            if raw_ref.startswith("proj_"):
                                candidate = raw_ref[5:]
                            if BuilderProject.objects.filter(project_id=candidate).exists():
                                target_project_id = candidate
                            elif "_" in candidate:
                                candidate_id = candidate.rsplit("_", 1)[0]
                                if BuilderProject.objects.filter(project_id=candidate_id).exists():
                                    target_project_id = candidate_id
                        elif BuilderProject.objects.filter(project_id=raw_ref).exists():
                            target_project_id = raw_ref

                    if not target_project_id and txn.gateway_payment_id:
                        target_project_id = BuilderProject.objects.filter(
                            builder=user
                        ).filter(
                            Q(project_id=txn.gateway_payment_id)
                        ).values_list("project_id", flat=True).first()

                    if target_project_id:
                        pending_projects = BuilderProject.objects.filter(
                            project_id=target_project_id,
                            builder=user,
                        ).filter(
                            Q(requires_payment=True, payment_status="pending")
                            | Q(payment_status="pending")
                            | Q(is_active=False)
                        )
                    else:
                        # General subscription pack: only activate up to available quota
                        from Subscriptions.services import get_builder_remaining_project_slots
                        slot_info = get_builder_remaining_project_slots(user)
                        slots_avail = slot_info.get("slots_remaining", 1) if slot_info.get("has_quota") else (sub.effective_max_listings or 1)
                        if slots_avail == 999:
                            slots_avail = 100
                        pending_projects = list(BuilderProject.objects.filter(
                            builder=user,
                            moderation_status="approved",
                        ).filter(
                            Q(requires_payment=True, payment_status="pending")
                            | Q(payment_status="pending")
                            | Q(is_active=False)
                        )[:slots_avail])

                    project_duration = plan.listing_duration_days or plan.duration_days or 90
                    for bproject in pending_projects:
                        # Idempotency guard: do not re-fulfill an already paid active project
                        if bproject.payment_status == "paid" and bproject.is_active:
                            continue
                        bproject.user_subscription = sub
                        bproject.payment_status = "paid" if plan.price > 0 else "not_required"
                        bproject.requires_payment = False
                        flds = ["user_subscription", "payment_status", "requires_payment", "updated_at"]
                        if bproject.moderation_status == "approved":
                            bproject.is_active = True
                            if not bproject.expires_at or bproject.expires_at <= now_ts:
                                bproject.expires_at = calculate_end_of_day_expiry(now_ts, project_duration)
                            flds.extend(["is_active", "expires_at"])
                        bproject.save(update_fields=flds)

                        if bproject.is_active:
                            try:
                                _safe_delay(send_builder_notification_task, "project", bproject.pk, "published")
                            except Exception as b_notif_err:
                                logger.warning("Failed to queue builder published notification: %s", b_notif_err)
                except Exception as bp_err:
                    logger.warning("Failed to auto-activate pending builder project: %s", bp_err)

                txn.is_fulfilled = True
                txn.save(update_fields=["is_fulfilled"])

    except Exception as e:
        logger.warning("Auto fulfillment failed for Txn %s: %s", txn.transaction_id, e)


@receiver(pre_save, sender=PaymentTransaction)
def on_payment_transaction_pre_save(sender, instance, **kwargs):
    """Caches previous status to prevent duplicate dispatch loops on minor edits or fulfillment saves."""
    if instance.pk:
        old = PaymentTransaction.objects.filter(pk=instance.pk).values("status").first()
        instance._previous_status = old["status"] if old else None
    else:
        instance._previous_status = None


@receiver(post_save, sender=PaymentTransaction)
def on_payment_transaction_saved(sender, instance, created, **kwargs):
    # Guard against recursive or metadata-only saves (is_fulfilled / invoice_number backfill)
    update_fields = kwargs.get("update_fields")
    if update_fields and set(update_fields) <= {"is_fulfilled", "invoice_number", "updated_at"}:
        return

    prev_status = getattr(instance, "_previous_status", None)
    status_changed = created or (prev_status != instance.status)

    if instance.status == PaymentStatus.SUCCESS:
        if not instance.is_fulfilled:
            fulfill_service(instance)
        if status_changed:
            _safe_dispatch("payment_success", instance.pk)
    elif instance.status == PaymentStatus.FAILED:
        if status_changed:
            _safe_dispatch("payment_failed", instance.pk)
    elif instance.status == PaymentStatus.REFUNDED:
        if str(instance.reference_id or "").startswith("PR-"):
            try:
                from Listings.models import PropertyRequest, PropertyRequestStatus
                from ContentManagement.models import BannerQueueStatus
                prop_req = PropertyRequest.objects.filter(request_id=str(instance.reference_id)).first()
                if prop_req:
                    prop_req.status = PropertyRequestStatus.CANCELLED
                    prop_req.payment_status = "refunded"
                    prop_req.locked_for_edit = True
                    prop_req.save(update_fields=["status", "payment_status", "locked_for_edit", "updated_at"])
                    if prop_req.banner_campaign:
                        prop_req.banner_campaign.is_active = False
                        prop_req.banner_campaign.queue_status = BannerQueueStatus.EXPIRED
                        prop_req.banner_campaign.save(update_fields=["is_active", "queue_status"])
            except Exception as ref_err:
                logger.warning("Failed to cancel PropertyRequest on transaction refund signal: %s", ref_err)
        if status_changed:
            _safe_dispatch("refund_processed", instance.pk)
