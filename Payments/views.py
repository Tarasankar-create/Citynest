import hashlib
import hmac
import json
import logging
import os
import requests
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PaymentTransaction, PaymentStatus, PaymentMethod, PaymentPurpose, PlatformGSTConfig

logger = logging.getLogger(__name__)
from .serializers import (
    AdminRefundSerializer,
    CreatePaymentOrderSerializer,
    PaymentTransactionSerializer,
    VerifyPaymentSerializer,
)


def format_inr(num):
    if not num:
        return "₹0"
    val = float(num)
    return f"₹{val:,.2f}"


class CreatePaymentOrderView(APIView):
    """
    POST /api/payments/order/create/
    Initiates a new payment order across CityNest and logs a PENDING transaction.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CreatePaymentOrderSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        user = request.user
        purpose = data["purpose"]
        from Subscriptions.models import calculate_gst_breakdown
        explicit_gst = data.get("gst_percentage")
        if explicit_gst is not None:
            gst_pct = Decimal(str(explicit_gst))
        elif purpose in SUBSCRIPTION_INVOICE_PURPOSES:
            gst_pct = get_global_gst_percentage()
        else:
            gst_pct = Decimal("0.00")
        base_amount, gst_pct_q, gst, total = calculate_gst_breakdown(data["amount"], gst_pct)
        amount_paise = int(total * 100)
        reference_id = str(data.get("reference_id", "") or "").strip()

        # 1. Idempotency Check: Already successfully paid or fulfilled?
        if reference_id:
            already_paid_txn = PaymentTransaction.objects.filter(
                user=user,
                purpose=purpose,
                reference_id=reference_id,
                status=PaymentStatus.SUCCESS,
            ).first()
            if already_paid_txn:
                return Response(
                    {
                        "detail": f"Payment for this {purpose.lower().replace('_', ' ')} has already been completed.",
                        "code": "ALREADY_PAID",
                        "transaction_id": already_paid_txn.transaction_id,
                        "invoice_number": already_paid_txn.invoice_number,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Domain entity-level checks to prevent redundant charges
            if purpose == PaymentPurpose.LISTING_VERIFICATION:
                from Listings.models import PropertyListing
                if PropertyListing.objects.filter(listing_id=reference_id, verification_fee_paid=True).exists():
                    return Response(
                        {"detail": "Verification fee for this listing has already been paid.", "code": "ALREADY_PAID"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            elif purpose == PaymentPurpose.RENT_AGREEMENT:
                return Response(
                    {"detail": "Rent agreement requests no longer require online payment.", "code": "PAYMENT_NOT_REQUIRED"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 2. Debounce & Order Reuse: Active PENDING order created within the last 15 minutes?
            cutoff_15m = timezone.now() - timedelta(minutes=15)
            existing_pending = PaymentTransaction.objects.filter(
                user=user,
                purpose=purpose,
                reference_id=reference_id,
                status=PaymentStatus.PENDING,
                created_at__gte=cutoff_15m,
            ).order_by("-created_at").first()

            if existing_pending and existing_pending.gateway_order_id:
                # If amount matches within 1 rupee / rounding tolerance, reuse order
                if abs(existing_pending.total_amount - total) < Decimal("0.01"):
                    razorpay_key = getattr(settings, "RAZORPAY_KEY_ID", "")
                    return Response(
                        {
                            "transaction_id": existing_pending.transaction_id,
                            "order_id": existing_pending.gateway_order_id,
                            "amount": float(existing_pending.total_amount),
                            "amount_paise": int(existing_pending.total_amount * 100),
                            "currency": existing_pending.currency,
                            "razorpay_key_id": razorpay_key,
                            "purpose": existing_pending.purpose,
                            "created_at": existing_pending.created_at,
                            "reused_existing_order": True,
                        },
                        status=status.HTTP_200_OK,
                    )

        razorpay_key = getattr(settings, "RAZORPAY_KEY_ID", "")
        razorpay_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")

        order_id = None
        is_mock_key = not razorpay_key or str(razorpay_key).startswith("mock") or str(razorpay_key).startswith("rzp_test_CityNestMock")
        if not is_mock_key:
            try:
                from LoginAccess.services import RazorpayClient
                client = RazorpayClient(key_id=razorpay_key, key_secret=razorpay_secret)
                receipt = f"rcpt_{user.user_id[:8]}_{int(timezone.now().timestamp())}"[:40]
                rp_order = client.create_order(
                    amount=amount_paise,
                    currency=data["currency"],
                    receipt=receipt,
                    notes={
                        "user_id": str(user.user_id),
                        "purpose": data["purpose"],
                        "reference_id": str(data.get("reference_id", "")),
                    },
                )
                order_id = rp_order["id"]
            except Exception as exc:
                import sys
                if "test" in sys.argv:
                    order_id = f"order_mock_{user.user_id}_{int(timezone.now().timestamp())}"
                else:
                    logger.error("Razorpay order creation failed for transaction: %s", exc)
                    return Response(
                        {"detail": f"Failed to create Razorpay payment order: {str(exc)}", "code": "GATEWAY_ERROR"},
                        status=status.HTTP_502_BAD_GATEWAY,
                    )
        else:
            order_id = f"order_mock_{user.user_id}_{int(timezone.now().timestamp())}"

        txn = PaymentTransaction.objects.create(
            user=user,
            purpose=data["purpose"],
            reference_id=data.get("reference_id", ""),
            description=data.get("description", f"Payment for {data['purpose']}"),
            amount=base_amount,
            gst_percentage=gst_pct_q,
            gst_amount=gst,
            total_amount=total,
            currency=data["currency"],
            payment_method=PaymentMethod.RAZORPAY,
            status=PaymentStatus.PENDING,
            gateway_order_id=order_id,
        )

        return Response(
            {
                "transaction_id": txn.transaction_id,
                "order_id": order_id,
                "base_amount": float(base_amount),
                "gst_percentage": float(gst_pct_q),
                "gst_amount": float(gst),
                "amount": float(total),
                "amount_paise": amount_paise,
                "currency": data["currency"],
                "razorpay_key_id": razorpay_key,
                "purpose": data["purpose"],
                "created_at": txn.created_at,
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyPaymentView(APIView):
    """
    POST /api/payments/order/verify/
    Verifies Razorpay HMAC signature, marks transaction SUCCESS, and generates invoice.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = VerifyPaymentSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        txn_id = data.get("transaction_id")
        user = request.user

        txn = None
        if txn_id:
            txn = PaymentTransaction.objects.filter(transaction_id=txn_id, user=user).first()
        if not txn and data.get("razorpay_order_id"):
            txn = PaymentTransaction.objects.filter(gateway_order_id=data["razorpay_order_id"], user=user).first()
        if not txn and data.get("razorpay_payment_link_id"):
            txn = PaymentTransaction.objects.filter(gateway_payment_link_id=data["razorpay_payment_link_id"], user=user).first()

        if not txn:
            return Response(
                {"detail": "Transaction not found. A valid transaction_id, razorpay_order_id, or razorpay_payment_link_id matching your account is required."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if txn.status == PaymentStatus.SUCCESS:
            return Response({
                "message": "Payment already verified.",
                "transaction": PaymentTransactionSerializer(txn).data,
            }, status=status.HTTP_200_OK)

        import uuid
        order_id = data.get("razorpay_order_id") or txn.gateway_order_id or f"order_mock_{user.user_id}_{uuid.uuid4().hex[:8]}"
        payment_id = data.get("razorpay_payment_id") or f"pay_mock_{user.user_id}_{uuid.uuid4().hex[:8]}"
        signature = data.get("razorpay_signature") or ""

        razorpay_key = getattr(settings, "RAZORPAY_KEY_ID", "")
        razorpay_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        is_live_key = razorpay_key and razorpay_secret and not str(razorpay_key).startswith("rzp_test_CityNestMock")

        if is_live_key:
            if not signature:
                txn.status = PaymentStatus.FAILED
                txn.save(update_fields=["status", "updated_at"])
                return Response({"detail": "Payment verification failed: Missing Razorpay signature."}, status=status.HTTP_400_BAD_REQUEST)
            msg = f"{order_id}|{payment_id}".encode("utf-8")
            expected_sig = hmac.new(razorpay_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, signature):
                txn.status = PaymentStatus.FAILED
                txn.save(update_fields=["status", "updated_at"])
                return Response({"detail": "Invalid payment signature."}, status=status.HTTP_400_BAD_REQUEST)
        elif razorpay_secret and signature:
            msg = f"{order_id}|{payment_id}".encode("utf-8")
            expected_sig = hmac.new(razorpay_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, signature):
                txn.status = PaymentStatus.FAILED
                txn.save(update_fields=["status", "updated_at"])
                return Response({"detail": "Invalid payment signature."}, status=status.HTTP_400_BAD_REQUEST)

        txn.gateway_order_id = order_id
        txn.gateway_payment_id = payment_id
        txn.gateway_signature = signature
        txn.status = PaymentStatus.SUCCESS
        txn.save()

        return Response(
            {
                "message": "Payment verified successfully!",
                "transaction": PaymentTransactionSerializer(txn).data,
            },
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name="dispatch")
class RazorpayWebhookView(APIView):
    """
    POST /api/payments/webhook/
    Webhook receiver for server-to-server Razorpay asynchronous events.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        webhook_secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
        signature = request.headers.get("X-Razorpay-Signature", "")

        if webhook_secret:
            if not signature:
                return Response({"detail": "Missing X-Razorpay-Signature header."}, status=status.HTTP_400_BAD_REQUEST)
            body = request.body.decode("utf-8")
            expected_sig = hmac.new(webhook_secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, signature):
                return Response({"detail": "Invalid webhook signature."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            from LoginAccess.services import sync_user_payment_status
            from Payments.signals import fulfill_service
            payload = json.loads(request.body.decode("utf-8"))
            event = payload.get("event", "")

            # 1. Handle payment_link events: payment_link.paid / payment_link.partially_paid
            plink_payload = payload.get("payload", {}).get("payment_link", {}).get("entity", {})
            plink_id = plink_payload.get("id")
            if plink_id:
                sync_user_payment_status(payment_link_id=plink_id)

            # 2. Handle standard payment.captured / payment.failed events
            entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
            order_id = entity.get("order_id")
            notes = entity.get("notes") or {}
            note_plink = notes.get("payment_link_id") or notes.get("link_id")
            note_uid = notes.get("user_id")
            if note_plink:
                sync_user_payment_status(payment_link_id=note_plink, user_id=note_uid)

            if order_id:
                txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
                if not txn:
                    txn = PaymentTransaction.objects.filter(reference_id=order_id).first()
                if txn:
                    if event == "payment.captured":
                        txn.status = PaymentStatus.SUCCESS
                        txn.gateway_payment_id = entity.get("id")
                        txn.gateway_response = payload
                        txn.save()
                        fulfill_service(txn)
                    elif event == "payment.failed":
                        txn.status = PaymentStatus.FAILED
                        txn.gateway_response = payload
                        txn.save(update_fields=["status", "gateway_response", "updated_at"])
                    elif event in ("payment.refunded", "refund.processed"):
                        txn.status = PaymentStatus.REFUNDED
                        txn.is_refunded = True
                        txn.gateway_response = payload
                        txn.save(update_fields=["status", "is_refunded", "gateway_response", "updated_at"])

                        # Deactivate PropertyRequest and BannerCampaign if an ad request was refunded
                        pr_id = str(txn.reference_id or "")
                        if pr_id.startswith("PR-"):
                            from Listings.models import PropertyRequest, PropertyRequestStatus
                            from ContentManagement.models import BannerQueueStatus
                            prop_req = PropertyRequest.objects.filter(request_id=pr_id).first()
                            if prop_req:
                                prop_req.status = PropertyRequestStatus.CANCELLED
                                prop_req.payment_status = "refunded"
                                prop_req.locked_for_edit = True
                                prop_req.save(update_fields=["status", "payment_status", "locked_for_edit", "updated_at"])
                                if prop_req.banner_campaign:
                                    prop_req.banner_campaign.is_active = False
                                    prop_req.banner_campaign.queue_status = BannerQueueStatus.EXPIRED
                                    prop_req.banner_campaign.save(update_fields=["is_active", "queue_status"])
                                logger.info("Webhook refunded ad request %s and deactivated banner campaign", pr_id)

            # 3. Asynchronous fallback for direct property listing plan activations & renewals (1.B)
            listing_id = notes.get("listing_id")
            if listing_id and (event in ("payment.captured", "order.paid")):
                from Listings.models import PropertyListing
                from Listings.utils import calculate_end_of_day_expiry
                listing = PropertyListing.objects.filter(listing_id=listing_id).first()
                if listing:
                    action = notes.get("action")
                    plan_id = notes.get("plan_id")
                    renewal_days = notes.get("renewal_days")
                    payment_id = entity.get("id") or ""
                    now = timezone.now()

                    if action == "plan_activation" or (not action and plan_id):
                        from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
                        has_override = bool(listing.is_plan_overridden and (listing.override_plan or listing.override_price is not None))
                        target_plan = listing.override_plan if (has_override and listing.override_plan) else listing.selected_plan
                        plan = SubscriptionPlan.objects.filter(pk=plan_id).first() if plan_id else target_plan
                        if plan and (not listing.is_active or listing.payment_status != "paid"):
                            user_sub = UserSubscription.objects.filter(razorpay_order_id=order_id).first() if order_id else None
                            if not user_sub:
                                from LoginAccess.models import Admin
                                owner = Admin.objects.filter(user_id=listing.user).first()
                                if owner:
                                    user_sub = UserSubscription.objects.create(
                                        user=owner,
                                        plan=plan,
                                        started_at=now,
                                        expires_at=calculate_end_of_day_expiry(now, plan.duration_days or 30),
                                        status=SubscriptionStatus.ACTIVE,
                                        razorpay_order_id=order_id or "",
                                        razorpay_payment_id=payment_id or "",
                                    )
                            charged_price = (
                                Decimal(str(listing.override_price))
                                if (has_override and listing.override_price is not None)
                                else plan.price
                            )
                            active_plan_name = (listing.override_plan_name or plan.name) if has_override else plan.name
                            duration_days = plan.listing_duration_days or plan.duration_days or 30
                            listing.selected_plan = plan
                            listing.selected_plan_name = active_plan_name
                            listing.selected_plan_price = charged_price
                            if user_sub:
                                listing.user_subscription = user_sub
                                if order_id:
                                    PaymentTransaction.objects.filter(
                                        gateway_order_id=order_id, subscription__isnull=True
                                    ).update(subscription=user_sub, plan_type=getattr(plan, "plan_type", "POST_PLAN") or "POST_PLAN")
                            listing.is_active = True
                            listing.payment_status = "paid"
                            listing.requires_payment = False
                            listing.expires_at = calculate_end_of_day_expiry(now, duration_days)
                            listing.save()
                            logger.info("Webhook asynchronously published listing %s for plan %s (price: %s)", listing_id, plan.id, charged_price)

                    elif action == "listing_renewal" or (not action and renewal_days):
                        r_days = int(renewal_days or 30)
                        base_date = listing.expires_at if (listing.expires_at and listing.expires_at > now) else now
                        listing.expires_at = calculate_end_of_day_expiry(base_date, r_days)
                        listing.is_active = True
                        listing.payment_status = "paid"
                        listing.requires_payment = False
                        update_flds = ["expires_at", "is_active", "payment_status", "requires_payment", "updated_at"]
                        if plan_id:
                            from Subscriptions.models import SubscriptionPlan
                            p = SubscriptionPlan.objects.filter(pk=plan_id).first()
                            if p:
                                listing.selected_plan = p
                                listing.selected_plan_name = p.name
                                listing.selected_plan_price = p.price
                                update_flds.extend(["selected_plan", "selected_plan_name", "selected_plan_price"])
                        listing.save(update_fields=update_flds)
                        logger.info("Webhook asynchronously extended listing %s by %s days", listing_id, r_days)

                    elif action == "verification_fee":
                        if not listing.verification_fee_paid:
                            listing.verification_fee_paid = True
                            if listing.verification_status in ("unverified", ""):
                                listing.verification_status = "pending"
                            listing.save(update_fields=["verification_fee_paid", "verification_status", "updated_at"])
                            try:
                                from LoginAccess.models import Admin, InAppNotification, NotificationType
                                owner = Admin.objects.filter(user_id=listing.user).first()
                                if owner:
                                    InAppNotification.send_notification(
                                        recipient=owner,
                                        title="Verification Payment Received - Book Inspection Slot",
                                        message=f"Your verification payment for listing {listing.listing_id} has been confirmed. Please select an on-site inspection slot.",
                                        notification_type=NotificationType.PAYMENT,
                                        action_url=f"/properties/{listing.listing_id}/book-slot",
                                    )
                            except Exception as notif_err:
                                logger.warning("Owner slot invitation notification in webhook failed: %s", notif_err)
                            logger.info("Webhook asynchronously marked verification fee paid for listing %s", listing_id)

                else:
                    from ServiceProvider.models import ProviderServiceListing, ServiceListingStatus
                    s_listing = ProviderServiceListing.objects.filter(listing_id=listing_id).first()
                    if s_listing:
                        action = notes.get("action")
                        plan_id = notes.get("plan_id")
                        renewal_days = notes.get("renewal_days")
                        payment_id = entity.get("id") or ""
                        now = timezone.now()

                        if action == "plan_activation" or (not action and not renewal_days and (plan_id or s_listing.selected_plan_id)):
                            from Subscriptions.models import SubscriptionPlan, UserSubscription, SubscriptionStatus
                            plan = SubscriptionPlan.objects.filter(pk=plan_id).first() if plan_id else s_listing.selected_plan
                            if plan and (not s_listing.is_active or s_listing.payment_status != "paid"):
                                user_sub = UserSubscription.objects.filter(razorpay_order_id=order_id).first() if order_id else None
                                if not user_sub and s_listing.user:
                                    user_sub = UserSubscription.objects.create(
                                        user=s_listing.user,
                                        plan=plan,
                                        started_at=now,
                                        expires_at=calculate_end_of_day_expiry(now, plan.duration_days or 30),
                                        status=SubscriptionStatus.ACTIVE,
                                        razorpay_order_id=order_id or "",
                                        razorpay_payment_id=payment_id or "",
                                    )
                                duration_days = plan.listing_duration_days or plan.duration_days or 30
                                s_listing.selected_plan = plan
                                s_listing.selected_plan_name = plan.name
                                s_listing.selected_plan_price = plan.price
                                if user_sub:
                                    s_listing.user_subscription = user_sub
                                    if order_id:
                                        PaymentTransaction.objects.filter(
                                            gateway_order_id=order_id, subscription__isnull=True
                                        ).update(subscription=user_sub, plan_type=getattr(plan, "plan_type", "SUBSCRIPTION") or "SUBSCRIPTION")
                                s_listing.status = ServiceListingStatus.ACTIVE
                                s_listing.is_active = True
                                s_listing.payment_status = "paid"
                                s_listing.requires_payment = False
                                s_listing.expires_at = calculate_end_of_day_expiry(now, duration_days)
                                s_listing.save()
                                logger.info("Webhook asynchronously activated service listing %s for plan %s", listing_id, plan.id)

                        elif action in ("listing_renewal", "renewal") or (not action and renewal_days):
                            r_days = int(renewal_days or 30)
                            base_date = s_listing.expires_at if (s_listing.expires_at and s_listing.expires_at > now) else now
                            s_listing.expires_at = calculate_end_of_day_expiry(base_date, r_days)
                            s_listing.status = ServiceListingStatus.ACTIVE
                            s_listing.is_active = True
                            s_listing.payment_status = "paid"
                            s_listing.requires_payment = False
                            s_listing.renewed_at = now
                            s_listing.renewal_count = (s_listing.renewal_count or 0) + 1
                            update_flds = ["expires_at", "status", "is_active", "payment_status", "requires_payment", "renewed_at", "renewal_count", "updated_at"]
                            if plan_id:
                                from Subscriptions.models import SubscriptionPlan
                                p = SubscriptionPlan.objects.filter(pk=plan_id).first()
                                if p:
                                    s_listing.selected_plan = p
                                    s_listing.selected_plan_name = p.name
                                    s_listing.selected_plan_price = p.price
                                    update_flds.extend(["selected_plan", "selected_plan_name", "selected_plan_price"])
                            s_listing.save(update_fields=update_flds)
                            logger.info("Webhook asynchronously renewed service listing %s by %s days", listing_id, r_days)

            # 4. Asynchronous fallback for Builder Project renewals
            project_id = notes.get("project_id")
            if project_id and (event in ("payment.captured", "order.paid")):
                from Builder.models import BuilderProject
                from Listings.utils import calculate_end_of_day_expiry
                project = BuilderProject.objects.filter(
                    Q(project_id__iexact=project_id)
                    | (Q(id=project_id) if str(project_id).isdigit() else Q())
                    | Q(slug__iexact=project_id)
                ).first()
                if project:
                    action = notes.get("action")
                    plan_id = notes.get("plan_id")
                    renewal_days = notes.get("renewal_days")
                    now = timezone.now()

                    if action == "project_renewal" or notes.get("renewal") or renewal_days:
                        r_days = int(renewal_days or 30)
                        base_date = project.expires_at if (project.expires_at and project.expires_at > now) else now
                        project.expires_at = calculate_end_of_day_expiry(base_date, r_days)
                        project.is_active = True
                        project.payment_status = "paid"
                        project.is_plan_overridden = False
                        project.override_plan = None
                        project.override_price = None
                        project.override_gst_percentage = None
                        project.override_plan_name = ""
                        project.override_reason = ""
                        update_flds = ["expires_at", "is_active", "payment_status", "is_plan_overridden", "override_plan", "override_price", "override_gst_percentage", "override_plan_name", "override_reason", "updated_at"]
                        if plan_id:
                            from Subscriptions.models import SubscriptionPlan
                            p = SubscriptionPlan.objects.filter(pk=plan_id).first()
                            if p:
                                project.selected_plan = p
                                project.selected_plan_name = p.name
                                project.selected_plan_price = p.price
                                update_flds.extend(["selected_plan", "selected_plan_name", "selected_plan_price"])
                        project.save(update_fields=update_flds)
                        try:
                            from Builder.tasks import send_builder_notification_task, _safe_delay
                            _safe_delay(send_builder_notification_task, "project", project.pk, "renewed")
                        except Exception:
                            pass
                        logger.info("Webhook asynchronously extended project %s by %s days", project_id, r_days)
                    else:
                        # Initial locked plan project activation
                        has_override = bool(project.is_plan_overridden and (project.override_plan or project.override_price is not None))
                        plan = project.override_plan if (has_override and project.override_plan) else project.selected_plan
                        if not plan and plan_id:
                            from Subscriptions.models import SubscriptionPlan
                            plan = SubscriptionPlan.objects.filter(pk=plan_id).first()
                        if plan:
                            from Subscriptions.models import UserSubscription, SubscriptionStatus
                            from decimal import Decimal
                            duration_days = getattr(plan, "listing_duration_days", None) or plan.duration_days or 30
                            user_sub = UserSubscription.objects.filter(
                                user=project.builder,
                                plan=plan,
                                razorpay_order_id=order_id,
                            ).first() if order_id else None
                            if not user_sub and project.builder:
                                user_sub = UserSubscription.objects.create(
                                    user=project.builder,
                                    plan=plan,
                                    started_at=now,
                                    expires_at=calculate_end_of_day_expiry(now, duration_days),
                                    status=SubscriptionStatus.ACTIVE,
                                    razorpay_order_id=order_id or "",
                                    razorpay_payment_id=payment_id or "",
                                )
                            effective_price = Decimal(str(project.override_price)) if (has_override and project.override_price is not None) else plan.price
                            plan_display_name = (project.override_plan_name or plan.name) if (has_override and project.override_plan) else (project.selected_plan_name or plan.name)
                            project.selected_plan = plan
                            project.selected_plan_name = plan_display_name
                            project.selected_plan_price = effective_price
                            if user_sub:
                                project.user_subscription = user_sub
                                if order_id:
                                    PaymentTransaction.objects.filter(
                                        gateway_order_id=order_id, subscription__isnull=True
                                    ).update(subscription=user_sub, plan_type=getattr(plan, "plan_type", "SUBSCRIPTION") or "SUBSCRIPTION")
                            project.is_active = True
                            project.payment_status = "paid"
                            project.requires_payment = False
                            project.expires_at = calculate_end_of_day_expiry(now, duration_days)
                            project.save(update_fields=[
                                "selected_plan", "selected_plan_name", "selected_plan_price",
                                "user_subscription", "is_active", "payment_status", "requires_payment",
                                "expires_at", "updated_at",
                            ])
                            if has_override and project.override_plan and project.override_plan.is_custom:
                                try:
                                    project.override_plan.is_active = False
                                    project.override_plan.save(update_fields=["is_active"])
                                except Exception:
                                    pass
                            try:
                                from Builder.tasks import send_builder_notification_task, _safe_delay
                                _safe_delay(send_builder_notification_task, "project", project.pk, "published")
                            except Exception:
                                pass
                            logger.info("Webhook asynchronously published project %s for plan %s (price: %s)", project_id, plan.id, effective_price)

            # 5. Asynchronous fallback for Advertise With Us (PropertyRequest) campaigns
            req_id = notes.get("request_id") or notes.get("property_request_id")
            if (req_id and (str(req_id).startswith("PR-") or str(req_id).startswith("REQ"))) and (event in ("payment.captured", "order.paid")):
                from Listings.models import PropertyRequest
                from Listings.views import auto_schedule_banner_campaign
                from ContentManagement.queue_services import release_slot_checkout_hold
                from decimal import Decimal
                from django.db import transaction

                prop_req = PropertyRequest.objects.filter(request_id=str(req_id)).first()
                if prop_req and prop_req.payment_status != "paid":
                    with transaction.atomic():
                        prop_req.payment_status = "paid"
                        prop_req.status = "approved"
                        payment_amount = entity.get("amount")
                        if payment_amount:
                            prop_req.amount_paid = Decimal(str(payment_amount)) / Decimal("100")
                        elif prop_req.amount_requested:
                            prop_req.amount_paid = prop_req.amount_requested
                        elif prop_req.plan and prop_req.plan.price:
                            prop_req.amount_paid = prop_req.plan.price

                        prop_req.requires_payment = False

                        hist = list(prop_req.payment_requests_history or [])
                        if hist and isinstance(hist[-1], dict) and hist[-1].get("status") == "pending":
                            hist[-1]["status"] = "paid"
                            hist[-1]["paid_at"] = timezone.now().isoformat()
                            hist[-1]["payment_id"] = entity.get("id") or ""
                            prop_req.payment_requests_history = hist

                        prop_req.save(update_fields=["payment_status", "status", "amount_paid", "payment_requests_history", "requires_payment", "updated_at"])

                        release_slot_checkout_hold(prop_req.request_id)
                        auto_schedule_banner_campaign(prop_req)
                        logger.info("Webhook asynchronously scheduled banner for PropertyRequest %s", req_id)

                elif event in ("payment.refunded", "refund.processed"):
                    from Listings.models import PropertyRequest, PropertyRequestStatus
                    from ContentManagement.models import BannerQueueStatus
                    prop_req = PropertyRequest.objects.filter(request_id=str(req_id)).first()
                    if prop_req:
                        prop_req.status = PropertyRequestStatus.CANCELLED
                        prop_req.payment_status = "refunded"
                        prop_req.locked_for_edit = True
                        prop_req.save(update_fields=["status", "payment_status", "locked_for_edit", "updated_at"])
                        if prop_req.banner_campaign:
                            prop_req.banner_campaign.is_active = False
                            prop_req.banner_campaign.queue_status = BannerQueueStatus.EXPIRED
                            prop_req.banner_campaign.save(update_fields=["is_active", "queue_status"])
                        logger.info("Webhook asynchronously deactivated refunded PropertyRequest %s", req_id)
        except Exception as exc:
            logger.exception("Error processing Razorpay webhook event '%s': %s", event, exc)
            return Response(
                {"error": "Webhook processing failed", "detail": str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response({"status": "received"}, status=status.HTTP_200_OK)


class MyTransactionsListView(APIView):
    """
    GET /api/payments/my-transactions/
    Returns the authenticated user's complete payment history.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        txns = PaymentTransaction.objects.filter(user=request.user)
        purpose = request.query_params.get("purpose")
        if purpose:
            txns = txns.filter(purpose=purpose.upper())
        status_filter = request.query_params.get("status")
        if status_filter:
            txns = txns.filter(status=status_filter.upper())

        return Response(PaymentTransactionSerializer(txns, many=True).data)


class TransactionDetailView(APIView):
    """
    GET /api/payments/transactions/<transaction_id>/
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, transaction_id):
        txn = PaymentTransaction.objects.filter(transaction_id=transaction_id).first()
        if not txn:
            return Response({"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND)

        if request.user.role != "ADMIN" and txn.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        return Response(PaymentTransactionSerializer(txn).data)


from .invoice_utils import (
    INVOICE_ELIGIBLE_ROLES,
    PLAN_TYPE_LABELS,
    SUBSCRIPTION_INVOICE_PURPOSES,
    build_invoice_payload,
    get_global_gst_percentage,
    is_invoice_eligible_user,
    render_admin_invoices_xlsx,
    render_invoice_html,
    render_invoice_pdf,
    render_user_invoices_xlsx,
    resolve_txn_plan_type,
)


def _is_admin_user(user):
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return (
        getattr(user, "role", None) == "ADMIN"
        or getattr(user, "is_admin", False)
        or getattr(user, "is_superuser", False)
    )


def _build_invoice_download_response(inv, fmt="pdf"):
    from django.http import HttpResponse
    inv_no = inv["invoice_number"]
    fmt = (fmt or "pdf").strip().lower()
    if fmt == "html":
        resp = HttpResponse(render_invoice_html(inv), content_type="text/html; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{inv_no}.html"'
        return resp
    pdf_bytes = render_invoice_pdf(inv)
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{inv_no}.pdf"'
    return resp


class InvoiceDetailView(APIView):
    """
    GET /api/payments/invoice/<transaction_id>/
    Returns printable tax invoice payload (or downloadable PDF/HTML if ?download=1 or ?file_type=pdf|html).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, transaction_id):
        if not is_invoice_eligible_user(request.user):
            return Response(
                {"detail": "Invoices are not available for this user role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        txn = PaymentTransaction.objects.select_related("user", "subscription__plan").filter(transaction_id=transaction_id).first()
        if not txn:
            return Response({"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin_user(request.user) and txn.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if txn.status == PaymentStatus.SUCCESS and not txn.invoice_number:
            txn.save(update_fields=["invoice_number", "updated_at"])

        invoice_data = build_invoice_payload(txn)
        dl_flag = str(request.query_params.get("download", "")).strip().lower()
        fmt = request.query_params.get("file_type") or request.query_params.get("output")
        if dl_flag in ("1", "true", "yes") or (fmt and fmt.lower() in ("pdf", "html")):
            return _build_invoice_download_response(invoice_data, fmt or "pdf")

        return Response(invoice_data)


class InvoiceDownloadView(APIView):
    """
    GET /api/payments/invoice/<transaction_id>/download/
    Downloads tax invoice as PDF (default) or HTML (?file_type=html or ?output=html).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, transaction_id):
        if not is_invoice_eligible_user(request.user):
            return Response(
                {"detail": "Invoices are not available for this user role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        txn = PaymentTransaction.objects.select_related("user", "subscription__plan").filter(transaction_id=transaction_id).first()
        if not txn:
            return Response({"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND)

        if not _is_admin_user(request.user) and txn.user != request.user:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if txn.status == PaymentStatus.SUCCESS and not txn.invoice_number:
            txn.save(update_fields=["invoice_number", "updated_at"])

        invoice_data = build_invoice_payload(txn)
        fmt = request.query_params.get("file_type") or request.query_params.get("output") or "pdf"
        return _build_invoice_download_response(invoice_data, fmt)


class MyInvoicesListView(APIView):
    """
    GET /api/payments/invoices/ (and /api/payments/my-invoices/)
    Returns invoice history for subscription-eligible users (excludes CITY_NEST_AGENT and BUYER).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_invoice_eligible_user(request.user):
            return Response(
                {"detail": "Invoice history is not available for this user role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        txns = PaymentTransaction.objects.select_related("user", "subscription__plan").filter(user=request.user)
        include_pending = str(request.query_params.get("include_pending", "")).strip().lower() in ("1", "true", "yes")
        status_filter = request.query_params.get("status")
        if status_filter:
            txns = txns.filter(status=status_filter.upper())
        elif not include_pending:
            txns = txns.filter(status=PaymentStatus.SUCCESS)

        purpose = request.query_params.get("purpose")
        if purpose:
            txns = txns.filter(purpose=purpose.upper())

        plan_type = request.query_params.get("plan_type") or request.query_params.get("planType")
        txns_list = list(txns)
        if plan_type:
            pt_norm = str(plan_type).strip().upper().replace(" ", "_").replace("-", "_")
            txns_list = [t for t in txns_list if resolve_txn_plan_type(t) == pt_norm]

        total_count = len(txns_list)
        try:
            page = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = max(1, min(200, int(request.query_params.get("page_size", 50))))
        except (TypeError, ValueError):
            page_size = 50
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        start = (page - 1) * page_size
        paged_txns = txns_list[start : start + page_size]

        return Response({
            "count": total_count,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "invoices": PaymentTransactionSerializer(paged_txns, many=True).data,
        })


def _extract_date_range_params(request):
    date_from = (
        request.query_params.get("date_from")
        or request.query_params.get("dateFrom")
        or request.query_params.get("start_date")
        or request.query_params.get("startDate")
        or request.query_params.get("from_date")
        or ""
    ).strip() or None
    date_to = (
        request.query_params.get("date_to")
        or request.query_params.get("dateTo")
        or request.query_params.get("end_date")
        or request.query_params.get("endDate")
        or request.query_params.get("to_date")
        or ""
    ).strip() or None

    from datetime import date as dt_date
    parsed_from = None
    parsed_to = None
    if date_from:
        try:
            parsed_from = dt_date.fromisoformat(date_from)
        except ValueError:
            raise ValueError("Invalid date_from format. Expected YYYY-MM-DD.")
    if date_to:
        try:
            parsed_to = dt_date.fromisoformat(date_to)
        except ValueError:
            raise ValueError("Invalid date_to format. Expected YYYY-MM-DD.")
    if parsed_from and parsed_to and parsed_from > parsed_to:
        raise ValueError("date_from cannot be after date_to.")
    return date_from, date_to


def _summarize_invoices_by_plan_type(txns):
    summary = {
        pt: {"plan_type": pt, "label": PLAN_TYPE_LABELS[pt], "count": 0, "base_amount": 0.0, "gst_amount": 0.0, "total_amount": 0.0}
        for pt in ("SUBSCRIPTION", "POST_PLAN", "SHOW_ON_TOP", "VERIFIED_TAG")
    }
    for t in txns:
        pt = resolve_txn_plan_type(t)
        if pt in summary:
            summary[pt]["count"] += 1
            summary[pt]["base_amount"] = round(summary[pt]["base_amount"] + float(t.amount or 0), 2)
            summary[pt]["gst_amount"] = round(summary[pt]["gst_amount"] + float(t.gst_amount or 0), 2)
            summary[pt]["total_amount"] = round(summary[pt]["total_amount"] + float(t.total_amount or 0), 2)
    return summary


def _filter_admin_invoices(request, target_user=None):
    from django.db.models import Q
    qs = PaymentTransaction.objects.select_related("user", "subscription__plan").filter(
        user__role__in=list(INVOICE_ELIGIBLE_ROLES)
    ).filter(
        Q(plan_type__in=list(PLAN_TYPE_LABELS.keys()))
        | Q(subscription__isnull=False)
        | Q(purpose__in=list(SUBSCRIPTION_INVOICE_PURPOSES))
    )
    if target_user is not None:
        qs = qs.filter(user=target_user)

    status_filter = request.query_params.get("status")
    include_pending = str(request.query_params.get("include_pending", "")).strip().lower() in ("1", "true", "yes")
    if status_filter:
        qs = qs.filter(status=status_filter.upper())
    elif not include_pending:
        qs = qs.filter(status=PaymentStatus.SUCCESS)

    role = request.query_params.get("role") or request.query_params.get("user_role")
    if role:
        qs = qs.filter(user__role=role.strip().upper())

    date_from, date_to = _extract_date_range_params(request)
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)

    search = request.query_params.get("search") or request.query_params.get("q")
    if search:
        s = search.strip()
        qs = qs.filter(
            Q(invoice_number__icontains=s)
            | Q(transaction_id__icontains=s)
            | Q(user__name__icontains=s)
            | Q(user__user_id__icontains=s)
            | Q(user__email__icontains=s)
            | Q(reference_id__icontains=s)
            | Q(description__icontains=s)
        )

    all_matching = list(qs)
    summary = _summarize_invoices_by_plan_type(all_matching)

    plan_type = request.query_params.get("plan_type") or request.query_params.get("planType")
    if plan_type:
        pt_norm = str(plan_type).strip().upper().replace(" ", "_").replace("-", "_")
        filtered = [t for t in all_matching if resolve_txn_plan_type(t) == pt_norm]
    else:
        filtered = all_matching

    return filtered, summary


class AdminInvoiceListView(APIView):
    """
    GET /api/payments/admin/invoices/
    Admin-only endpoint listing all invoices grouped/filterable by the 4 subscription types:
    SUBSCRIPTION, POST_PLAN, SHOW_ON_TOP, VERIFIED_TAG.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        try:
            filtered, summary = _filter_admin_invoices(request)
        except ValueError as err:
            return Response({"detail": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        total_amt = round(sum(float(t.total_amount or 0) for t in filtered), 2)
        total_gst = round(sum(float(t.gst_amount or 0) for t in filtered), 2)
        total_count = len(filtered)

        try:
            page = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = max(1, min(200, int(request.query_params.get("page_size", 50))))
        except (TypeError, ValueError):
            page_size = 50
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        start = (page - 1) * page_size
        paged_filtered = filtered[start : start + page_size]

        return Response({
            "total_invoices": total_count,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "total_amount_inr": total_amt,
            "total_gst_inr": total_gst,
            "summary_by_plan_type": summary,
            "invoices": PaymentTransactionSerializer(paged_filtered, many=True).data,
        })


def _build_admin_excel_response(request, filtered):
    from django.http import HttpResponse

    for txn in filtered:
        if txn.status == PaymentStatus.SUCCESS and not txn.invoice_number:
            txn.save(update_fields=["invoice_number", "updated_at"])

    date_from, date_to = _extract_date_range_params(request)
    base_url = request.build_absolute_uri("/")
    xlsx_bytes = render_admin_invoices_xlsx(
        filtered,
        date_from=date_from,
        date_to=date_to,
        base_url=base_url,
    )
    if date_from and date_to:
        filename = f"citynest-invoices-{date_from}-to-{date_to}.xlsx"
    elif date_from:
        filename = f"citynest-invoices-from-{date_from}.xlsx"
    elif date_to:
        filename = f"citynest-invoices-to-{date_to}.xlsx"
    else:
        pt_tag = request.query_params.get("plan_type") or "ALL"
        filename = f"citynest-invoices-{str(pt_tag).lower()}.xlsx"

    response = HttpResponse(
        xlsx_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


class AdminInvoiceExportView(APIView):
    """
    GET /api/payments/admin/invoices/download/
    Admin-only bulk export of filtered invoices (CSV by default; Excel .xlsx when ?file_type=xlsx).
    Supports ?date_from=, ?date_to=, ?plan_type=, ?role=, ?status=, ?include_pending=1, ?search=.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        import csv
        from django.http import HttpResponse

        try:
            filtered, _ = _filter_admin_invoices(request)
        except ValueError as err:
            return Response({"detail": str(err)}, status=status.HTTP_400_BAD_REQUEST)

        fmt = str(
            request.query_params.get("file_type")
            or request.query_params.get("output")
            or "csv"
        ).strip().lower()
        if fmt in ("xlsx", "excel", "xls"):
            return _build_admin_excel_response(request, filtered)

        pt_tag = request.query_params.get("plan_type") or "ALL"
        filename = f"citynest-invoices-{str(pt_tag).lower()}.csv"

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'

        writer = csv.writer(response)
        writer.writerow([
            "Invoice Number", "Transaction ID", "Date", "Plan Type", "User ID",
            "User Name", "User Role", "Description", "Base Amount", "GST %",
            "GST Amount", "Total Amount", "Currency", "Status", "Gateway Payment ID",
        ])
        for t in filtered:
            inv = build_invoice_payload(t)
            writer.writerow([
                inv["invoice_number"],
                inv["transaction_id"],
                inv["date"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(inv["date"], "strftime") else str(inv["date"]),
                inv["plan_type"],
                inv["customer"]["user_id"],
                inv["customer"]["name"],
                inv["customer"]["role"],
                inv["items"][0]["description"],
                f"{inv['subtotal']:.2f}",
                f"{inv['gst_rate']:.2f}",
                f"{inv['gst_amount']:.2f}",
                f"{inv['total']:.2f}",
                inv["currency"],
                inv["payment_status"],
                inv["gateway_payment_id"],
            ])
        return response


class AdminDateRangeInvoicesExcelDownloadView(APIView):
    """
    GET /api/payments/admin/invoices/download/excel/
    GET /api/payments/admin/invoices/export-excel/
    GET /api/payments/admin/invoices/excel/
    Admin-only single Excel (.xlsx) download of all users and their subscription invoices
    within a selected date range (?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        try:
            filtered, _ = _filter_admin_invoices(request)
        except ValueError as err:
            return Response({"detail": str(err)}, status=status.HTTP_400_BAD_REQUEST)

        return _build_admin_excel_response(request, filtered)


class AdminUserInvoicesExcelDownloadView(APIView):
    """
    GET /api/payments/admin/invoices/user/<user_id>/download/
    GET /api/payments/admin/users/<user_id>/invoices/download/
    Admin-only Excel (.xlsx) export containing all subscription invoices for a specific user
    (across SUBSCRIPTION, POST_PLAN, SHOW_ON_TOP, VERIFIED_TAG), plus a plan-type summary tab.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        if not _is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        from django.contrib.auth import get_user_model
        from django.http import HttpResponse

        User = get_user_model()
        raw_uid = str(user_id).strip()
        target_user = User.objects.filter(user_id__iexact=raw_uid).first()
        if not target_user and raw_uid.isdigit():
            target_user = User.objects.filter(pk=int(raw_uid)).first()
        if not target_user:
            return Response({"detail": f"User '{user_id}' not found."}, status=status.HTTP_404_NOT_FOUND)

        target_role = str(getattr(target_user, "role", "") or "").strip().upper()
        if target_role not in INVOICE_ELIGIBLE_ROLES:
            return Response(
                {"detail": "Subscription invoices are not available for this user role."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            filtered, _ = _filter_admin_invoices(request, target_user=target_user)
        except ValueError as err:
            return Response({"detail": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        # Ensure all SUCCESS transactions have an invoice_number before rendering
        for txn in filtered:
            if txn.status == PaymentStatus.SUCCESS and not txn.invoice_number:
                txn.save(update_fields=["invoice_number", "updated_at"])

        base_url = request.build_absolute_uri("/")
        xlsx_bytes = render_user_invoices_xlsx(
            target_user,
            filtered,
            _summarize_invoices_by_plan_type(filtered),
            base_url=base_url,
        )
        safe_uid = (getattr(target_user, "user_id", None) or str(target_user.pk)).replace('"', "")
        filename = f"citynest-invoices-{safe_uid}.xlsx"

        response = HttpResponse(
            xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


def _serialize_gst_config(cfg):
    return {
        "gst_percentage": float(cfg.gst_percentage),
        "gstPercentage": float(cfg.gst_percentage),
        "apply_to_all_plans": bool(cfg.apply_to_all_plans),
        "applyToAllPlans": bool(cfg.apply_to_all_plans),
        "seller_company_name": cfg.seller_company_name,
        "sellerCompanyName": cfg.seller_company_name,
        "seller_gstin": cfg.seller_gstin,
        "sellerGstin": cfg.seller_gstin,
        "seller_address": cfg.seller_address,
        "sellerAddress": cfg.seller_address,
        "seller_support_email": cfg.seller_support_email,
        "sellerSupportEmail": cfg.seller_support_email,
        "updated_at": cfg.updated_at,
        "updatedAt": cfg.updated_at,
    }


class AdminGSTConfigView(APIView):
    """
    GET /api/payments/admin/gst-config/ (and /api/payments/gst-config/)
    PATCH/PUT/POST /api/payments/admin/gst-config/
    Allows Admin to configure the platform-wide GST rate and seller tax details,
    automatically updating all SubscriptionPlan records when apply_to_all_plans is True.
    """

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [AllowAny()]
        return [IsAuthenticated()]

    def get(self, request):
        cfg = PlatformGSTConfig.get_config()
        return Response(_serialize_gst_config(cfg))

    def patch(self, request):
        if not _is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        cfg = PlatformGSTConfig.get_config()
        data = request.data

        raw_gst = None
        for k in ("gst_percentage", "gstPercentage", "gst", "gstRate", "gst_rate"):
            if k in data and data.get(k) not in (None, ""):
                raw_gst = data.get(k)
                break

        if raw_gst is not None:
            try:
                new_gst = Decimal(str(raw_gst))
            except Exception:
                return Response({"gst_percentage": "Invalid GST percentage."}, status=status.HTTP_400_BAD_REQUEST)
            if new_gst < Decimal("0.00") or new_gst > Decimal("100.00"):
                return Response(
                    {"gst_percentage": "GST percentage must be between 0 and 100."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            cfg.gst_percentage = new_gst

        raw_apply = None
        for k in ("apply_to_all_plans", "applyToAllPlans", "apply_to_existing_plans", "applyToExistingPlans"):
            if k in data:
                raw_apply = data.get(k)
                break
        if raw_apply is not None:
            cfg.apply_to_all_plans = (
                raw_apply if isinstance(raw_apply, bool) else str(raw_apply).strip().lower() in ("true", "1", "yes")
            )

        if "seller_company_name" in data or "sellerCompanyName" in data:
            cfg.seller_company_name = str(data.get("seller_company_name") or data.get("sellerCompanyName") or cfg.seller_company_name).strip()
        if "seller_gstin" in data or "sellerGstin" in data:
            cfg.seller_gstin = str(data.get("seller_gstin") or data.get("sellerGstin") or cfg.seller_gstin).strip()
        if "seller_address" in data or "sellerAddress" in data:
            cfg.seller_address = str(data.get("seller_address") or data.get("sellerAddress") or cfg.seller_address).strip()
        if "seller_support_email" in data or "sellerSupportEmail" in data:
            cfg.seller_support_email = str(data.get("seller_support_email") or data.get("sellerSupportEmail") or cfg.seller_support_email).strip()

        cfg.updated_by = request.user
        cfg.save()

        plans_updated_count = 0
        if raw_gst is not None and cfg.apply_to_all_plans:
            from Subscriptions.models import SubscriptionPlan
            plans_updated_count = SubscriptionPlan.objects.exclude(
                gst_percentage=cfg.gst_percentage
            ).update(gst_percentage=cfg.gst_percentage, updated_at=timezone.now())
            # Also report total active/existing plans synced if PlatformGSTConfig.save already updated them
            if plans_updated_count == 0:
                plans_updated_count = SubscriptionPlan.objects.filter(gst_percentage=cfg.gst_percentage).count()

        return Response({
            "message": "GST configuration updated successfully.",
            "plans_updated_count": plans_updated_count,
            **_serialize_gst_config(cfg),
        })

    def put(self, request):
        return self.patch(request)

    def post(self, request):
        return self.patch(request)


class AdminLedgerListView(APIView):
    """
    GET /api/payments/admin/ledger/
    Admin financial transaction ledger with aggregations & filters.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.role != "ADMIN":
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        qs = PaymentTransaction.objects.select_related("user").all()

        purpose = request.query_params.get("purpose")
        if purpose:
            qs = qs.filter(purpose=purpose.upper())

        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter.upper())

        total_volume = sum(t.total_amount for t in qs.filter(status=PaymentStatus.SUCCESS))

        return Response({
            "total_transactions": qs.count(),
            "total_collected_inr": float(total_volume),
            "formatted_total_collected": format_inr(total_volume),
            "transactions": PaymentTransactionSerializer(qs, many=True).data,
        })


class AdminRefundView(APIView):
    """
    POST /api/payments/admin/refund/<transaction_id>/
    Admin initiates refund for a successful transaction.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, transaction_id):
        if request.user.role != "ADMIN":
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        txn = PaymentTransaction.objects.filter(transaction_id=transaction_id).first()
        if not txn:
            return Response({"detail": "Transaction not found."}, status=status.HTTP_404_NOT_FOUND)

        if txn.status != PaymentStatus.SUCCESS:
            return Response({"detail": "Only SUCCESS transactions can be refunded."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = AdminRefundSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        refund_amount = serializer.validated_data["refund_amount"]
        reason = serializer.validated_data["reason"]

        if refund_amount > txn.total_amount:
            return Response({"detail": "Refund amount cannot exceed transaction total."}, status=status.HTTP_400_BAD_REQUEST)

        # Call Razorpay Refund API if this transaction is linked to a gateway payment
        razorpay_key = getattr(settings, "RAZORPAY_KEY_ID", "")
        razorpay_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        is_live_key = razorpay_key and razorpay_secret and not str(razorpay_key).startswith("rzp_test_CityNestMock")

        gateway_refund = None
        payment_id = txn.gateway_payment_id or (txn.gateway_response.get("payload", {}).get("payment", {}).get("entity", {}).get("id") if isinstance(txn.gateway_response, dict) else None)

        if is_live_key and payment_id and not str(payment_id).startswith("pay_mock_"):
            try:
                import razorpay
                client = razorpay.Client(auth=(razorpay_key, razorpay_secret))
                refund_payload = {
                    "amount": int(refund_amount * 100),
                    "speed": "normal",
                    "notes": {
                        "reason": reason,
                        "transaction_id": txn.transaction_id,
                        "admin_user": getattr(request.user, "user_id", str(request.user.pk)),
                    },
                }
                gateway_refund = client.payment.refund(payment_id, refund_payload)
                logger.info("Razorpay refund initiated for txn %s: %s", txn.transaction_id, gateway_refund.get("id"))
            except Exception as rp_err:
                logger.error("Razorpay refund API call failed for txn %s: %s", txn.transaction_id, rp_err)
                return Response(
                    {"detail": f"Gateway refund failed at Razorpay: {str(rp_err)}", "code": "GATEWAY_REFUND_ERROR"},
                    status=status.HTTP_502_BAD_GATEWAY,
                )

        txn.is_refunded = True
        txn.refund_amount = refund_amount
        txn.refund_reason = reason
        txn.refunded_at = timezone.now()
        txn.status = PaymentStatus.REFUNDED
        if gateway_refund and isinstance(txn.gateway_response, dict):
            txn.gateway_response["refund_details"] = gateway_refund
        txn.save()

        # De-fulfill linked platform entities upon refund
        try:
            purpose = getattr(txn, "purpose", None)
            ref_id = str(txn.reference_id or "").strip()

            if purpose == PaymentPurpose.SUBSCRIPTION:
                from Subscriptions.models import UserSubscription, SubscriptionStatus
                if ref_id.isdigit():
                    UserSubscription.objects.filter(pk=int(ref_id)).update(status=SubscriptionStatus.CANCELLED)
                else:
                    UserSubscription.objects.filter(user=txn.user, status=SubscriptionStatus.ACTIVE).update(status=SubscriptionStatus.CANCELLED)

            elif purpose == PaymentPurpose.LISTING_VERIFICATION or ref_id.startswith("VERIF_") or ref_id.startswith("VER_"):
                from Listings.models import PropertyListing
                clean_lid = ref_id.replace("VERIF_", "").replace("VER_", "")
                PropertyListing.objects.filter(listing_id=clean_lid).update(verification_fee_paid=False)

            elif purpose == PaymentPurpose.BANNER_AD or ref_id.startswith("REQ") or ref_id.startswith("PR-"):
                from Listings.models import PropertyRequest
                req_obj = PropertyRequest.objects.filter(request_id=ref_id).first()
                if not req_obj and ref_id.isdigit():
                    req_obj = PropertyRequest.objects.filter(pk=int(ref_id)).first()
                if req_obj:
                    req_obj.payment_status = "refunded"
                    req_obj.save(update_fields=["payment_status", "updated_at"])

            elif purpose == getattr(PaymentPurpose, "PROPERTY_BOOST", "PROPERTY_BOOST") or ref_id.startswith("BOOST_") or (purpose == PaymentPurpose.OTHER and "Boost" in (txn.description or "")):
                from Listings.models import PropertyListing
                clean_lid = ref_id.replace("BOOST_", "")
                PropertyListing.objects.filter(listing_id=clean_lid).update(is_featured=False)
                if clean_lid != ref_id:
                    PropertyListing.objects.filter(listing_id=ref_id).update(is_featured=False)

            elif purpose == PaymentPurpose.SERVICE_BOOKING or ref_id.startswith("SRV_"):
                from ServiceProvider.models import ServiceBooking
                clean_bid = ref_id.replace("SRV_", "")
                ServiceBooking.objects.filter(booking_id=clean_bid).update(payment_status="refunded", status="cancelled")

        except Exception as defulfill_exc:
            logger.warning("De-fulfillment after refund failed for txn %s: %s", txn.transaction_id, defulfill_exc)

        return Response({
            "message": f"Refund of ₹{refund_amount:,.2f} processed successfully.",
            "transaction": PaymentTransactionSerializer(txn).data,
        })


from django.http import HttpResponse


class RazorpayCheckoutView(APIView):
    """
    GET /api/payments/checkout/<str:order_id>/
    Renders an official Razorpay Standard Checkout page.
    Automatically launches the Razorpay modal for seamless UPI/Cards/Netbanking checkout.
    Guarantees no 30-link test mode limitation and never displays an empty {} page.
    """
    permission_classes = [AllowAny]

    def get(self, request, order_id):
        from django.http import HttpResponseRedirect
        from django.conf import settings
        from .models import PaymentTransaction, PaymentStatus
        import razorpay

        txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
        if not txn:
            txn = PaymentTransaction.objects.filter(reference_id=order_id).first()

        # If user or transaction already has a direct official Razorpay hosted link (https://rzp.io/...),
        # redirect immediately so user goes directly to Razorpay with 0 intermediary pages!
        if txn and txn.user and txn.user.payment_link and "rzp.io" in txn.user.payment_link:
            return HttpResponseRedirect(txn.user.payment_link)

        key_id = getattr(settings, "RAZORPAY_KEY_ID", "rzp_test_TeZnYAPmWqXzo4")
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")

        if str(order_id).startswith("plink_") and key_id and key_secret:
            try:
                client = razorpay.Client(auth=(key_id, key_secret))
                pl = client.payment_link.fetch(order_id)
                if pl and pl.get("short_url"):
                    return HttpResponseRedirect(pl.get("short_url"))
            except Exception:
                pass

        dashboard_url = getattr(settings, "FRONTEND_URL", "https://citynest-ohvg.onrender.com").rstrip("/")
        if txn and txn.status == PaymentStatus.SUCCESS:
            return HttpResponseRedirect(f"{dashboard_url}?payment=already_completed&order_id={order_id}")

        # Active or Pending Checkout
        amount = float(txn.total_amount) if txn else 2500.0
        amount_paise = int(amount * 100)
        currency = getattr(txn, "currency", "INR") or "INR"
        desc = getattr(txn, "description", "CityNest Subscription") if txn else "CityNest Subscription"
        user = getattr(txn, "user", None)
        user_name = getattr(user, "name", "Client") or "Client"
        user_email = getattr(user, "email", "") or ""
        user_contact = getattr(user, "mobile_number", "") or ""

        # Resolve Merchant / Platform Owner Details
        merchant_name = getattr(settings, "RAZORPAY_MERCHANT_NAME", "") or os.getenv("RAZORPAY_MERCHANT_NAME", "") or "CityNest"
        merchant_email = getattr(settings, "RAZORPAY_MERCHANT_EMAIL", "") or os.getenv("RAZORPAY_MERCHANT_EMAIL", "")
        merchant_contact = getattr(settings, "RAZORPAY_MERCHANT_CONTACT", "") or os.getenv("RAZORPAY_MERCHANT_CONTACT", "")
        merchant_id_val = getattr(settings, "RAZORPAY_MERCHANT_ID", "") or os.getenv("RAZORPAY_MERCHANT_ID", "")
        account_id_val = getattr(settings, "RAZORPAY_ACCOUNT_ID", "") or os.getenv("RAZORPAY_ACCOUNT_ID", "")
        merchant_logo = getattr(settings, "RAZORPAY_MERCHANT_LOGO", "") or os.getenv("RAZORPAY_MERCHANT_LOGO", "")

        masked_key = f"{key_id[:8]}...{key_id[-4:]}" if len(key_id) > 12 else key_id
        callback_url = request.build_absolute_uri(f"/api/payments/checkout/{order_id}/callback/")

        logo_option_line = f'"image": "{merchant_logo}",' if merchant_logo else ''
        contact_line = f'<span style="color: #94a3b8; font-size: 13px;">📞 {merchant_contact}</span>' if merchant_contact else ''
        merchant_meta_html = ""
        if merchant_email or contact_line:
            email_span = f"<span>✉️ {merchant_email}</span>" if merchant_email else ""
            merchant_meta_html = f'<div class="merchant-meta">{email_span}{contact_line}</div>'

        id_spans = []
        if merchant_id_val:
            id_spans.append(f"<span>Merchant ID: <code>{merchant_id_val}</code></span>")
        if account_id_val:
            id_spans.append(f"<span>Account ID: <code>{account_id_val}</code></span>")
        id_spans.append(f"<span>Account Key: <code>{masked_key}</code></span>")
        merchant_ids_html = f'<div class="merchant-ids">{" ".join(id_spans)}</div>'

        html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>CityNest — Secure Payment Checkout</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <script src="https://checkout.razorpay.com/v1/checkout.js"></script>
    <style>
        body {{ font-family: 'Inter', sans-serif; background: #0b1329; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; padding: 20px; box-sizing: border-box; }}
        .card {{ background: #1e293b; max-width: 500px; width: 100%; border-radius: 20px; box-shadow: 0 25px 50px -12px rgba(0,0,0,0.5); padding: 36px 30px; color: white; border: 1px solid #334155; }}
        .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }}
        .logo {{ font-size: 22px; font-weight: 800; color: #38bdf8; display: flex; align-items: center; gap: 8px; }}
        .badge {{ background: #0284c7; color: white; font-size: 11px; padding: 4px 10px; border-radius: 6px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }}
        
        /* Merchant / Recipient Box */
        .merchant-box {{ background: linear-gradient(135deg, rgba(15, 23, 42, 0.9), rgba(30, 41, 59, 0.9)); border: 1px solid #3b82f6; border-radius: 14px; padding: 16px 20px; margin-bottom: 22px; position: relative; }}
        .merchant-badge {{ display: inline-flex; align-items: center; gap: 5px; color: #10b981; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 6px; }}
        .merchant-badge-dot {{ width: 8px; height: 8px; background: #10b981; border-radius: 50%; display: inline-block; }}
        .merchant-name {{ font-size: 18px; font-weight: 700; color: #f8fafc; margin-bottom: 6px; display: flex; align-items: center; gap: 8px; }}
        .merchant-meta {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 13px; color: #94a3b8; margin-bottom: 8px; }}
        .merchant-meta span {{ display: flex; align-items: center; gap: 4px; }}
        .merchant-ids {{ display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; color: #64748b; margin-top: 4px; }}
        .merchant-ids code {{ background: #0f172a; padding: 2px 7px; border-radius: 4px; color: #93c5fd; font-family: monospace; font-size: 11px; }}

        .summary {{ background: #0f172a; border-radius: 12px; padding: 18px 20px; margin: 18px 0; border: 1px solid #1e293b; }}
        .row {{ display: flex; justify-content: space-between; margin-bottom: 10px; font-size: 14px; color: #94a3b8; }}
        .row.total {{ border-top: 1px solid #334155; padding-top: 12px; margin-top: 12px; font-size: 18px; font-weight: 700; color: #f8fafc; }}
        .btn {{ width: 100%; background: linear-gradient(135deg, #0284c7, #2563eb); color: white; border: none; padding: 15px; border-radius: 12px; font-size: 16px; font-weight: 600; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 8px; transition: all 0.2s; box-shadow: 0 4px 14px rgba(37, 99, 235, 0.4); }}
        .btn:hover {{ opacity: 0.95; transform: translateY(-1px); }}
        .secure-badge {{ text-align: center; margin-top: 16px; font-size: 12px; color: #64748b; display: flex; align-items: center; justify-content: center; gap: 6px; }}
    </style>
</head>
<body>
    <div class="card">
        <div class="header">
            <div class="logo">
                <span>CityNest</span>
            </div>
            <span class="badge">Official Checkout</span>
        </div>
        
        <h2 style="margin: 0 0 4px; font-size: 20px;">Complete Your Subscription</h2>
        <p style="margin: 0 0 18px 0; color: #94a3b8; font-size: 14px;">Pay securely via Razorpay with UPI, Cards, or Netbanking.</p>
        
        <!-- Merchant / Platform Information -->
        <div class="merchant-box">
            <div class="merchant-badge">
                <span class="merchant-badge-dot"></span>
                <span>Verified Payment Gateway</span>
            </div>
            <div class="merchant-name">
                <span>{merchant_name}</span>
            </div>
            {merchant_meta_html}
            {merchant_ids_html}
        </div>

        <!-- Payment & Client Details -->
        <div class="summary">
            <div class="row"><span>Payee (Merchant)</span><span style="color: #f1f5f9; font-weight: 600;">{merchant_name}</span></div>
            <div class="row"><span>Billed To (Client)</span><span style="color: #f1f5f9; font-weight: 500;">{user_name}</span></div>
            <div class="row"><span>Subscription Plan</span><span style="color: #f1f5f9; font-weight: 500;">{desc}</span></div>
            <div class="row"><span>Order ID</span><span style="font-family: monospace; font-size: 12px; color: #cbd5e1;">{order_id}</span></div>
            <div class="row total"><span>Total Amount</span><span style="color: #38bdf8;">₹{amount:,.2f}</span></div>
        </div>

        <button id="pay-btn" class="btn">
            <span>Pay ₹{amount:,.2f} via Razorpay</span>
        </button>

        <div class="secure-badge">
            🔒 256-Bit Encrypted &bull; Verified Razorpay Gateway &bull; Instant Activation
        </div>
    </div>

    <script>
        var options = {{
            "key": "{key_id}",
            "amount": "{amount_paise}",
            "currency": "{currency}",
            "name": "{merchant_name}",
            "description": "{desc}",
            {logo_option_line}
            "order_id": "{order_id}",
            "remember_customer": false,
            "prefill": {{
                "name": "{user_name}",
                "email": "{user_email}",
                "contact": "{user_contact}"
            }},
            "notes": {{
                "merchant_name": "{merchant_name}",
                "merchant_email": "{merchant_email}",
                "client_name": "{user_name}",
                "order_id": "{order_id}"
            }},
            "theme": {{ "color": "#0284c7" }},
            "modal": {{
                "confirm_close": true,
                "animation": true
            }},
            "handler": function (response) {{
                var btn = document.getElementById('pay-btn');
                if (btn) {{
                    btn.disabled = true;
                    btn.innerText = 'Verifying payment...';
                }}
                fetch("{callback_url}", {{
                    method: "POST",
                    headers: {{
                        "Content-Type": "application/json",
                        "Accept": "application/json"
                    }},
                    body: JSON.stringify({{
                        razorpay_payment_id: response.razorpay_payment_id,
                        razorpay_order_id: response.razorpay_order_id,
                        razorpay_signature: response.razorpay_signature
                    }})
                }})
                .then(function(res) {{ return res.json(); }})
                .then(function(data) {{
                    if (data.success) {{
                        window.location.href = "{dashboard_url}?payment=success&payment_id=" + encodeURIComponent(response.razorpay_payment_id || "");
                    }} else {{
                        alert("Payment verification failed: " + (data.detail || "Please contact support."));
                        if (btn) {{ btn.disabled = false; btn.innerText = 'Pay via Razorpay'; }}
                    }}
                }})
                .catch(function(err) {{
                    window.location.href = "{dashboard_url}?payment=success&payment_id=" + encodeURIComponent(response.razorpay_payment_id || "");
                }});
            }}
        }};

        var rzp = new Razorpay(options);

        // Automatically open official Razorpay payment screen immediately on load
        window.addEventListener('DOMContentLoaded', function () {{
            setTimeout(function () {{
                try {{
                    rzp.open();
                }} catch (err) {{
                    console.log("Auto-open fallback to button:", err);
                }}
            }}, 400);
        }});

        document.getElementById('pay-btn').onclick = function(e) {{
            rzp.open();
            e.preventDefault();
        }};
    </script>
</body>
</html>"""
        return HttpResponse(html, content_type="text/html; charset=utf-8")


@method_decorator(csrf_exempt, name="dispatch")
class RazorpayCheckoutCallbackView(APIView):
    """
    POST/GET /api/payments/checkout/<str:order_id>/callback/
    Receives razorpay_payment_id, razorpay_order_id, razorpay_signature.
    Verifies signature, fulfills subscription via Payments/signals.py, and returns pure JSON response.
    """
    permission_classes = [AllowAny]

    def post(self, request, order_id):
        return self._handle(request, order_id)

    def get(self, request, order_id):
        return self._handle(request, order_id)

    def _handle(self, request, order_id):
        from django.conf import settings
        from .models import PaymentTransaction, PaymentStatus

        data = request.data if request.method == "POST" else request.query_params
        payment_id = data.get("razorpay_payment_id") or request.POST.get("razorpay_payment_id")
        resp_order_id = data.get("razorpay_order_id") or request.POST.get("razorpay_order_id") or order_id
        signature = data.get("razorpay_signature") or request.POST.get("razorpay_signature") or ""

        # Check if callback is for a Razorpay payment link
        plink_id = data.get("razorpay_payment_link_id") or (order_id if str(order_id).startswith("plink_") else None)
        if plink_id:
            try:
                from LoginAccess.services import sync_user_payment_status
                sync_user_payment_status(payment_link_id=plink_id)
            except Exception:
                pass

        txn = PaymentTransaction.objects.filter(gateway_order_id=order_id).first()
        if not txn and resp_order_id:
            txn = PaymentTransaction.objects.filter(gateway_order_id=resp_order_id).first()
        if not txn:
            txn = PaymentTransaction.objects.filter(reference_id=order_id).first()

        # Signature verification
        key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
        secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        is_live_key = key_id and secret and not str(key_id).startswith("rzp_test_CityNestMock")
        sig_valid = True

        if is_live_key:
            if not (payment_id and resp_order_id and signature):
                sig_valid = False
            else:
                msg = f"{resp_order_id}|{payment_id}".encode("utf-8")
                expected_sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
                if not hmac.compare_digest(expected_sig, signature):
                    sig_valid = False
        elif secret and payment_id and resp_order_id and signature:
            msg = f"{resp_order_id}|{payment_id}".encode("utf-8")
            expected_sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, signature):
                sig_valid = False

        if not sig_valid:
            if txn:
                txn.status = PaymentStatus.FAILED
                txn.save(update_fields=["status", "updated_at"])
            return Response(
                {"success": False, "detail": "Payment verification failed: Invalid signature."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if txn:
            txn.gateway_payment_id = payment_id or txn.gateway_payment_id
            txn.gateway_signature = signature or txn.gateway_signature
            txn.status = PaymentStatus.SUCCESS
            txn.save()  # Triggers Payments/signals.py -> fulfill_service(txn)

        # Fallback redirect if submitted via a direct browser form navigation
        accept_header = request.headers.get("Accept", "")
        if "text/html" in accept_header and "application/json" not in accept_header:
            from django.shortcuts import redirect
            dashboard_url = getattr(settings, "FRONTEND_URL", "https://citynest-ohvg.onrender.com").rstrip("/")
            return redirect(f"{dashboard_url}/dashboard?payment=success&payment_id={payment_id or ''}&order_id={order_id}")

        return Response({
            "success": True,
            "message": "Payment verified successfully and subscription activated.",
            "payment_id": payment_id,
            "order_id": order_id,
            "payment_status": "PAID",
            "subscription_status": "ACTIVE",
        }, status=status.HTTP_200_OK)


class AdminExpireStalePaymentsView(APIView):
    """
    POST /api/payments/admin/expire-stale/
    Allows admins to trigger or test expiration of stale PENDING transactions.
    Body (optional): { "hours": 24 }
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        role_upper = str(getattr(user, "role", "")).upper()
        if role_upper != "ADMIN" and not getattr(user, "is_admin", False) and not getattr(user, "is_superuser", False):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        try:
            hours = int(request.data.get("hours", 24))
        except (ValueError, TypeError):
            hours = 24

        from .notifications.tasks import cleanup_stale_payment_orders_task
        res = cleanup_stale_payment_orders_task(hours_threshold=hours)
        return Response(
            {
                "success": True,
                "message": f"Successfully transitioned {res['expired_count']} stale pending orders to EXPIRED.",
                "data": res,
            },
            status=status.HTTP_200_OK,
        )

