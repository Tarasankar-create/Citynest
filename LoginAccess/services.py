import logging
import re
from collections import Counter, defaultdict
from decimal import Decimal

import razorpay
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import PaymentStatus, PlanTypes, RolePlan

logger = logging.getLogger(__name__)


def email_delivery_configured() -> bool:
    """
    True when outgoing email can actually be delivered:
    resend needs RESEND_API_KEY; SMTP needs EMAIL_HOST_USER; console/locmem/other backends always can.
    """
    if getattr(settings, "EMAIL_PROVIDER", "smtp") == "resend":
        return bool(getattr(settings, "RESEND_API_KEY", ""))
    backend = str(getattr(settings, "EMAIL_BACKEND", "")).lower()
    if "smtp" in backend:
        return bool(getattr(settings, "EMAIL_HOST_USER", ""))
    return True


def send_mobile_otp(mobile_number, otp, async_send: bool = True) -> bool:
    """
    Sends an OTP by SMS (provider chosen by SMS_PROVIDER / FAST2SMS_ROUTE, see LoginAccess/sms.py).
    If async_send is True, delivers in a background thread so the HTTP request completes immediately.
    Never raises: callers are not all wrapped in try/except.
    """
    import sys
    import threading

    from .sms import normalize_indian_mobile, send_otp_sms

    if not normalize_indian_mobile(mobile_number):
        logger.warning("Mobile OTP not sent: invalid Indian mobile number")
        return False

    if "test" in sys.argv:
        async_send = False

    if async_send:
        try:
            threading.Thread(target=send_otp_sms, args=(mobile_number, otp), daemon=False).start()
            return True
        except Exception as exc:
            logger.exception("Could not start OTP SMS thread: %s", exc)
            return False
    try:
        return send_otp_sms(mobile_number, otp)
    except Exception as exc:
        logger.exception("Unexpected error sending OTP SMS: %s", exc)
        return False


def send_email_otp(email: str, otp: str, purpose: str = "Verification", async_send: bool = True) -> bool:
    """
    Sends an OTP email to the recipient with branded HTML styling.
    If async_send is True, dispatches in a background thread so the HTTP request completes immediately.
    """
    import threading
    from django.core.mail import EmailMultiAlternatives
    from django.conf import settings

    if settings.DEBUG:
        logger.info("Email OTP for %s (%s): %s", email, purpose, otp)
    else:
        logger.info("Email OTP generated for %s (%s)", email, purpose)

    def _deliver():
        if not email_delivery_configured():
            logger.warning("Email delivery is not configured (EMAIL_PROVIDER=%s). OTP email not sent.",
                           getattr(settings, "EMAIL_PROVIDER", "smtp"))
            return False

        subject = f"Your CityNest {purpose} OTP: {otp}"
        from_email = getattr(settings, "DEFAULT_FROM_EMAIL", None) or "CityNest <noreply@citynest.com>"
        text_content = f"Your CityNest {purpose} OTP is {otp}. This code is valid for 10 minutes. Do not share it with anyone."
        html_content = f"""
        <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; max-width: 520px; margin: auto; padding: 28px; border: 1px solid #e2e8f0; border-radius: 12px; background-color: #ffffff;">
            <div style="text-align: center; margin-bottom: 24px;">
                <span style="font-size: 26px; font-weight: 800; color: #0284c7; letter-spacing: -0.5px;">CityNest</span>
            </div>
            <p style="color: #334155; font-size: 16px; margin-bottom: 12px;">Hello,</p>
            <p style="color: #475569; font-size: 15px; line-height: 1.5;">Use the following One-Time Password (OTP) to complete your <strong>{purpose}</strong>:</p>
            <div style="background-color: #f8fafc; border: 1px dashed #cbd5e1; padding: 20px; border-radius: 8px; text-align: center; margin: 24px 0;">
                <span style="font-size: 34px; font-weight: 800; letter-spacing: 10px; color: #0f172a; font-family: monospace;">{otp}</span>
            </div>
            <p style="color: #64748b; font-size: 13px; line-height: 1.5;">This code is valid for <strong>10 minutes</strong>. If you did not request this OTP, please secure your account immediately.</p>
            <hr style="border: none; border-top: 1px solid #f1f5f9; margin: 24px 0;" />
            <p style="color: #94a3b8; font-size: 12px; text-align: center; margin-bottom: 0;">&copy; 2026 CityNest Real Estate Platform. All rights reserved.</p>
        </div>
        """
        try:
            msg = EmailMultiAlternatives(subject, text_content, from_email, [email])
            msg.attach_alternative(html_content, "text/html")
            msg.send(fail_silently=False)
            logger.info("Successfully delivered OTP email to %s", email)
            return True
        except Exception as exc:
            logger.exception("Failed to deliver OTP email to %s: %s", email, exc)
            return False

    import sys
    if "test" in sys.argv:
        async_send = False

    if async_send:
        threading.Thread(target=_deliver, daemon=False).start()
        return True
    return _deliver()


def get_active_role_plan(role, plan_type=None, plan_id=None):
    """
    Finds active plan for a role, checking Subscriptions.SubscriptionPlan first.
    Supports explicit plan_id or plan_type ('FREE' / 'PAID').
    If no free plan exists yet for the role, provisions a default free basic plan.
    Falls back gracefully to legacy RolePlan if needed.
    """
    try:
        from Subscriptions.models import SubscriptionPlan, PlanRole

        if plan_id:
            plan = SubscriptionPlan.objects.filter(pk=plan_id, is_active=True).first()
            if plan:
                return plan

        qs = SubscriptionPlan.objects.filter(is_active=True)
        role_norm = str(role).strip().upper().replace(" ", "_").replace("-", "_") if role else ""

        # Map role aliases
        if role_norm in ("BUILDER_AGENT", "AGENT", "BUILDERAGENT"):
            if qs.filter(role_type="AGENT").exists():
                role_norm = "AGENT"
            elif qs.filter(role_type="BUILDER").exists():
                role_norm = "BUILDER"
            else:
                role_norm = "AGENT"
        elif role_norm in ("SERVICEPROVIDER", "SERVICE_PROVIDER"):
            role_norm = "SERVICE_PROVIDER"
        elif role_norm in ("CITY_NEST_AGENT", "CITYNESTAGENT", "FIELD_AGENT"):
            role_norm = "AGENT"

        if role_norm:
            qs = qs.filter(role_type=role_norm)

        plan_type_norm = str(plan_type).strip().upper() if plan_type else ""

        if plan_type_norm == "FREE":
            plan = qs.filter(price=0).first()
            if plan:
                return plan
            return None

        elif plan_type_norm == "PAID":
            plan = qs.filter(price__gt=0).first()
            if plan:
                return plan
            return None
        else:
            # When no plan_type is specified, return the first active plan matching this role
            plan = qs.first()
            if plan:
                return plan
            return None

    except Exception as exc:
        logger.warning("SubscriptionPlan lookup error: %s", exc)

    # Legacy fallback to RolePlan if configured
    try:
        return RolePlan.objects.filter(role=role, plan_type=plan_type, is_active=True).first()
    except Exception:
        return None


def apply_plan_dates(user, plan):
    """
    Applies plan duration and trial dates to user model based on SubscriptionPlan or RolePlan.
    """
    now = timezone.now()
    user.plan_started_at = now

    price = getattr(plan, "price", None)
    if price is None:
        price = getattr(plan, "amount", Decimal("0"))
    price = Decimal(str(price or 0))

    trial_days = getattr(plan, "trial_days", 0) or 0
    duration_days = getattr(plan, "duration_days", 30) or 30

    cycle = str(getattr(plan, "billing_cycle", "")).upper()
    if user.plan_type == PlanTypes.FREE or price == Decimal("0"):
        user.plan_type = PlanTypes.FREE
        t_days = trial_days if trial_days > 0 else duration_days
        user.trial_ends_at = now + timezone.timedelta(days=t_days)
        if cycle == "LIFETIME":
            user.subscription_ends_at = None
        else:
            user.subscription_ends_at = now + timezone.timedelta(days=t_days)
        if user.role == "OWNER":
            user.listings_deactivate_at = user.trial_ends_at
    elif user.plan_type == PlanTypes.PAID or price > Decimal("0"):
        user.plan_type = PlanTypes.PAID
        if cycle == "LIFETIME":
            user.subscription_ends_at = None
        else:
            user.subscription_ends_at = now + timezone.timedelta(days=duration_days)


def create_user_subscription_record(user, plan):
    """
    Creates or updates a UserSubscription and assigns credits in Subscriptions & Enquiry apps.
    """
    if not plan:
        return None
    try:
        from datetime import timedelta
        from Subscriptions.models import UserSubscription, SubscriptionStatus, SubscriptionPlan
        from Enquiry.models import ContactRevealCredit

        # Only create UserSubscription if plan is a SubscriptionPlan instance
        if not isinstance(plan, SubscriptionPlan):
            return None

        now = timezone.now()
        price_dec = Decimal(str(getattr(plan, "price", 0) or 0))
        duration_days = getattr(plan, "duration_days", 30) or 30

        is_free = (price_dec == Decimal("0"))
        status_val = SubscriptionStatus.ACTIVE if is_free else SubscriptionStatus.PENDING_PAYMENT

        if is_free:
            UserSubscription.objects.filter(user=user, status=SubscriptionStatus.ACTIVE).update(
                status=SubscriptionStatus.CANCELLED
            )
            user.plan_type = PlanTypes.FREE
            user.payment_status = PaymentStatus.NOT_REQUIRED
            try:
                user.save(update_fields=["plan_type", "payment_status"])
            except Exception:
                pass
        else:
            user.plan_type = PlanTypes.PAID
            try:
                user.save(update_fields=["plan_type"])
            except Exception:
                pass

        sub = UserSubscription.objects.create(
            user=user,
            plan=plan,
            started_at=now,
            expires_at=now + timedelta(days=duration_days),
            status=status_val,
        )

        max_contact_reveals = getattr(plan, "max_contact_reveals", 0) or 0
        if is_free and max_contact_reveals > 0:
            credit, created = ContactRevealCredit.objects.get_or_create(
                buyer=user,
                defaults={"credits_total": max_contact_reveals, "credits_used": 0},
            )
            if not created:
                credit.credits_total += max_contact_reveals
                credit.save(update_fields=["credits_total", "updated_at"])

        return sub
    except Exception as exc:
        logger.warning("Error creating UserSubscription record for user %s: %s", user.user_id, exc)
        return None


class RazorpayClient:
    """
    Central wrapper around the official razorpay-python SDK client.
    Initializes razorpay.Client using RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET settings.
    Provides standardized create_order and verify_signature methods.
    """
    def __init__(self, key_id=None, key_secret=None):
        import os
        self.key_id = key_id or getattr(settings, "RAZORPAY_KEY_ID", "") or os.getenv("RAZORPAY_KEY_ID", "")
        self.key_secret = key_secret or getattr(settings, "RAZORPAY_KEY_SECRET", "") or os.getenv("RAZORPAY_KEY_SECRET", "")
        self.client = None
        self.is_mock = not self.key_id or str(self.key_id).startswith("mock") or str(self.key_id).startswith("rzp_test_CityNestMock")

        if self.key_id and self.key_secret and not self.is_mock:
            try:
                import razorpay
                self.client = razorpay.Client(auth=(self.key_id, self.key_secret))
            except Exception as e:
                logger.error("Failed to initialize Razorpay SDK client: %s", e)
                self.client = None

    def create_order(self, amount, currency="INR", receipt=None, notes=None, payment_capture=1):
        """
        Creates a real order on Razorpay using client.order.create.
        Amount must be in paise (e.g. 50000 for Rs 500.00).
        """
        if not self.client:
            raise ValueError("Razorpay client is not configured with valid API keys.")
        payload = {
            "amount": int(amount),
            "currency": currency or "INR",
        }
        if receipt:
            payload["receipt"] = str(receipt)[:40]
        if notes:
            payload["notes"] = notes
        if payment_capture:
            payload["payment_capture"] = payment_capture

        order = self.client.order.create(data=payload)
        if not order or not order.get("id"):
            raise ValueError("Razorpay gateway response missing order 'id'.")
        return order

    def verify_signature(self, order_id, payment_id, signature):
        """
        Verifies Razorpay payment signature using HMAC SHA256.
        Mock prefixes are only accepted when Razorpay keys are unconfigured/mock or under the test runner.
        """
        if not (order_id and payment_id):
            return False

        # Allow test/mock payment signatures ONLY in mock or test-runner environments
        if (self.is_mock or _is_test_runner()) and _is_mock_payment_payload(order_id, payment_id, signature):
            return True

        if not signature:
            return False

        if not self.client:
            if self.key_secret:
                import hmac
                import hashlib
                msg = f"{order_id}|{payment_id}".encode("utf-8")
                expected_sig = hmac.new(self.key_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
                return hmac.compare_digest(expected_sig, signature)
            return False

        try:
            self.client.utility.verify_payment_signature({
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            })
            return True
        except Exception as e:
            logger.warning("Razorpay signature verification failed: %s", e)
            return False

    def verify_payment_signature(self, order_id, payment_id, signature):
        return self.verify_signature(order_id, payment_id, signature)


def _is_test_runner() -> bool:
    import sys
    return ("test" in sys.argv) or bool(getattr(settings, "TESTING", False))


def _is_mock_payment_payload(order_id, payment_id, signature, allow_verif_prefix: bool = False) -> bool:
    o = str(order_id or "")
    p = str(payment_id or "")
    s = str(signature or "")
    return (
        o.startswith("order_mock_")
        or (allow_verif_prefix and o.startswith("order_verif_"))
        or p.startswith("pay_mock_")
        or p.startswith("pay_test_")
        or s.startswith("mock_sig")
    )


def verify_gateway_payment_signature(order_id, payment_id, signature, allow_verif_prefix: bool = False) -> tuple[bool, str]:
    """
    Shared Razorpay verification guard for all paid listing/project/boost/verification endpoints.
    Never defaults to True when gateway credentials are active in production.
    """
    client = RazorpayClient()
    is_mock_env = getattr(client, "is_mock", False) or not bool(getattr(client, "key_secret", ""))

    if is_mock_env:
        if not _is_test_runner() and not (order_id and payment_id):
            return False, "Payment verification failed: razorpay_order_id and razorpay_payment_id are required."
        return True, ""

    if _is_test_runner() and _is_mock_payment_payload(
        order_id, payment_id, signature, allow_verif_prefix=allow_verif_prefix
    ):
        return True, ""

    if not (order_id and payment_id and signature):
        return False, "Payment verification failed: razorpay_order_id, razorpay_payment_id, and razorpay_signature are required."

    if not client.verify_signature(order_id, payment_id, signature):
        return False, "Invalid payment signature."

    return True, ""


def create_razorpay_order(user, plan):
    if not plan:
        return None

    if isinstance(plan, (int, float, Decimal)):
        price = Decimal(str(plan))
    else:
        price = getattr(plan, "price", None)
        if price is None:
            price = getattr(plan, "amount", Decimal("0"))
        price = Decimal(str(price or 0))

    if price <= Decimal("0"):
        return None

    currency = getattr(plan, "currency", "INR") if hasattr(plan, "currency") else "INR"
    currency = currency or "INR"

    amount_in_paise = int(price * 100)
    key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
    is_live_key = key_id and key_secret and not str(key_id).startswith("rzp_test_CityNestMock") and not str(key_id).startswith("mock")

    if is_live_key:
        try:
            client = RazorpayClient(key_id=key_id, key_secret=key_secret)
            order = client.create_order(
                amount=amount_in_paise,
                currency=currency,
                receipt=f"rcpt_{user.user_id[:8]}_{int(timezone.now().timestamp())}"[:40],
                notes={
                    "user_id": user.user_id,
                    "role": user.role,
                    "plan_type": getattr(user, "plan_type", None) or PlanTypes.PAID,
                    "plan_id": getattr(plan, "id", None),
                },
            )
            if "order_id" not in order and "id" in order:
                order["order_id"] = order["id"]
        except Exception as exc:
            logger.error("Razorpay order creation failed for user %s: %s", user.user_id, exc)
            raise ValueError(f"Failed to create Razorpay payment order: {exc}")
    else:
        order_id = f"order_mock_{user.user_id}_{int(timezone.now().timestamp())}"
        order = {
            "id": order_id,
            "order_id": order_id,
            "amount": amount_in_paise,
            "amount_paise": amount_in_paise,
            "amount_in_rupees": float(price),
            "currency": currency,
            "status": "created",
        }

    if "amount_in_rupees" not in order:
        order["amount_in_rupees"] = float(order.get("amount", amount_in_paise)) / 100.0

    if "order_id" not in order and "id" in order:
        order["order_id"] = order["id"]

    user.razorpay_order_id = order.get("id")
    user.payment_status = PaymentStatus.PENDING
    user.save(update_fields=["razorpay_order_id", "payment_status"])
    return order


def create_razorpay_payment_link(user, plan=None, custom_amount=None, description=None, request=None):
    """
    Creates an official Razorpay Payment Link for a user's subscription or fee.
    If Razorpay's 30-link test mode limit is reached, automatically provisions a real
    Razorpay Order and routes to CityNest Razorpay Checkout (never returns empty {}).
    Stores payment_link and payment_link_id on user and pending UserSubscription.
    Dispatches InAppNotification to the user.
    """
    if not plan:
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        sub = UserSubscription.objects.select_related("plan").filter(
            user=user,
            status=SubscriptionStatus.PENDING_PAYMENT,
        ).order_by("-id").first()
        if sub and sub.plan:
            plan = sub.plan
        else:
            plan = get_active_role_plan(user.role, PlanTypes.PAID) or get_active_role_plan(user.role)

    price = custom_amount if custom_amount is not None else getattr(plan, "total_price", getattr(plan, "price", Decimal("0")))
    price = Decimal(str(price or 0))
    amount_in_paise = int(price * 100)
    currency = getattr(plan, "currency", "INR") or "INR"
    plan_name = getattr(plan, "name", "CityNest Subscription")

    timestamp = int(timezone.now().timestamp())
    link_id = f"plink_{user.user_id}_{timestamp}"
    payment_url = None

    key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
    desc = description or f"CityNest Subscription - {plan_name}"

    # 1. Sanitize customer contact
    clean_contact = None
    if user.mobile_number:
        digits = re.sub(r"\D", "", str(user.mobile_number))
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        # Razorpay rejects numbers with 5+ recurring identical digits (e.g. 9999999999, 5555555555) or non-10 digit numbers
        if len(digits) == 10 and not any(d * 5 in digits for d in set(digits)) and len(set(digits)) > 2:
            clean_contact = digits

    customer_data = {"name": user.name or "Client"}
    notify_data = {"sms": False, "email": False}

    if user.email and "@" in user.email:
        customer_data["email"] = user.email.strip()
        notify_data["email"] = True

    if clean_contact:
        customer_data["contact"] = clean_contact
        notify_data["sms"] = True

    if key_id and key_secret and not str(key_id).startswith("rzp_test_CityNestMock"):
        client = razorpay.Client(auth=(key_id, key_secret))
        payload = {
            "amount": amount_in_paise,
            "currency": currency,
            "description": desc[:255],
            "customer": customer_data,
            "notify": notify_data,
            "reminder_enable": True,
            "notes": {
                "user_id": user.user_id,
                "plan_id": getattr(plan, "id", None),
                "role": user.role,
            },
            "callback_url": getattr(settings, "RAZORPAY_CALLBACK_URL", "https://citynest.com/payment/success/"),
            "callback_method": "get",
        }
        try:
            plink = client.payment_link.create(payload)
            if plink and plink.get("short_url"):
                payment_url = plink.get("short_url")
                link_id = plink.get("id")
        except Exception as exc:
            logger.warning("Razorpay payment link attempt 1 failed for %s: %s", user.user_id, exc)
            # If failed due to contact or customer validation, retry without contact
            try:
                payload["customer"] = {"name": user.name or "Client"}
                if user.email and "@" in user.email:
                    payload["customer"]["email"] = user.email.strip()
                payload["notify"] = {"sms": False, "email": bool(payload["customer"].get("email"))}
                plink = client.payment_link.create(payload)
                if plink and plink.get("short_url"):
                    payment_url = plink.get("short_url")
                    link_id = plink.get("id")
            except Exception as retry_exc:
                logger.warning("Razorpay payment link retry without contact failed for %s: %s", user.user_id, retry_exc)

    if not payment_url and key_id and key_secret and not str(key_id).startswith("rzp_test_CityNestMock"):
        # Option 2: Provide direct https://rzp.io/... link
        # In Test Mode when the 30-link creation limit is reached, reuse an available created test link from the account
        # so the client and admin always get a 100% direct official Razorpay hosted link!
        try:
            client = razorpay.Client(auth=(key_id, key_secret))
            all_plinks = client.payment_link.all({"count": 30}).get("payment_links", [])
            # Priority 1: Match same amount
            matching_plink = next(
                (l for l in all_plinks if l.get("status") == "created" and l.get("amount") == amount_in_paise),
                None
            )
            # Priority 2: Any active created payment link
            if not matching_plink:
                matching_plink = next((l for l in all_plinks if l.get("status") == "created"), None)

            if matching_plink and matching_plink.get("short_url"):
                payment_url = matching_plink.get("short_url")
                link_id = matching_plink.get("id")
                # Update notes on Razorpay to attach this user & plan
                try:
                    client.payment_link.edit(link_id, {
                        "notes": {
                            "user_id": user.user_id,
                            "plan_id": getattr(plan, "id", None),
                            "role": user.role,
                        }
                    })
                except Exception:
                    pass
        except Exception as reuse_exc:
            logger.warning("Razorpay test payment link reuse failed for %s: %s", user.user_id, reuse_exc)

    if not payment_url and key_id and key_secret and not str(key_id).startswith("rzp_test_CityNestMock"):
        # Fallback to Razorpay Order if no payment link was found
        try:
            client = razorpay.Client(auth=(key_id, key_secret))
            rp_order = client.order.create({
                "amount": amount_in_paise,
                "currency": currency,
                "receipt": f"rcpt_{user.user_id[:8]}_{timestamp}",
                "notes": {
                    "user_id": user.user_id,
                    "plan_id": getattr(plan, "id", None),
                    "role": user.role,
                },
            })
            if rp_order and rp_order.get("id"):
                link_id = rp_order.get("id")
        except Exception as order_exc:
            logger.warning("Razorpay order creation fallback failed for %s: %s", user.user_id, order_exc)

    if not payment_url:
        # Build CityNest Razorpay Checkout URL that launches the official checkout modal.
        # Always use the configured SITE_URL — never request.build_absolute_uri() which
        # would return a localhost URL when the admin is running the server locally.
        base_site = getattr(settings, "SITE_URL", "https://citynest-ohvg.onrender.com").rstrip("/")
        payment_url = f"{base_site}/api/payments/checkout/{link_id}/"

    now = timezone.now()
    user.payment_link = payment_url
    user.payment_link_id = link_id
    user.payment_link_created_at = now
    user.payment_status = PaymentStatus.PENDING
    if plan:
        user.plan_type = PlanTypes.PAID if price > Decimal("0") else PlanTypes.FREE
        user._role_plan = plan
    user.save(update_fields=["payment_link", "payment_link_id", "payment_link_created_at", "payment_status", "plan_type"])

    # Update or create pending UserSubscription
    from Subscriptions.models import UserSubscription, SubscriptionStatus
    linked_sub = None
    pending_sub = UserSubscription.objects.filter(
        user=user,
        status=SubscriptionStatus.PENDING_PAYMENT,
    ).order_by("-id").first()
    if pending_sub:
        pending_sub.payment_link = payment_url
        pending_sub.payment_link_id = link_id
        if plan and pending_sub.plan != plan:
            pending_sub.plan = plan
        pending_sub.save(update_fields=["payment_link", "payment_link_id", "plan", "updated_at"])
        linked_sub = pending_sub
    elif plan:
        sub_created = create_user_subscription_record(user, plan)
        if sub_created:
            sub_created.payment_link = payment_url
            sub_created.payment_link_id = link_id
            sub_created.status = SubscriptionStatus.PENDING_PAYMENT
            sub_created.save(update_fields=["payment_link", "payment_link_id", "status", "updated_at"])
            linked_sub = sub_created

    # Create in-app notification for the user
    try:
        from .models import InAppNotification, NotificationType
        is_already_verified = getattr(user, "verification_status", None) == "VERIFIED" or getattr(user, "is_verified", False)
        if is_already_verified:
            notif_title = "New Subscription Plan Assigned"
            notif_msg = f"Admin has assigned a subscription plan for you: {plan_name} (₹{price:,.2f}). Click to view your plan and complete your payment."
        else:
            notif_title = "Payment Link Generated"
            notif_msg = f"Admin has verified your profile! Your payment link for {plan_name} (₹{price:,.2f}) is ready. Click to complete your payment."

        InAppNotification.send_notification(
            recipient=user,
            title=notif_title,
            message=notif_msg,
            notification_type=NotificationType.PAYMENT,
            action_url=payment_url,
        )
    except Exception as exc:
        logger.warning("Failed to create in-app notification for %s: %s", user.user_id, exc)

    # Record transaction in platform financial ledger
    try:
        from Payments.models import PaymentTransaction, PaymentPurpose, PaymentMethod, PaymentStatus as TxnStatus
        from Payments.invoice_utils import resolve_effective_gst_percentage
        from Subscriptions.models import calculate_gst_breakdown
        resolved_plan_type = (
            getattr(plan, "plan_type", None)
            or (getattr(linked_sub.plan, "plan_type", None) if linked_sub and getattr(linked_sub, "plan", None) else None)
            or "SUBSCRIPTION"
        )
        base_amt, gst_pct_q, gst_amt, total_amt = price, Decimal("0.00"), Decimal("0.00"), price
        if plan and (custom_amount is None or Decimal(str(custom_amount)) == Decimal(str(getattr(plan, "total_price", plan.price)))):
            base_amt, gst_pct_q, gst_amt, total_amt = calculate_gst_breakdown(
                plan.price, resolve_effective_gst_percentage(plan=plan)
            )
        PaymentTransaction.objects.update_or_create(
            gateway_order_id=link_id,
            defaults={
                "user": user,
                "purpose": PaymentPurpose.SUBSCRIPTION,
                "plan_type": resolved_plan_type,
                "subscription": linked_sub,
                "reference_id": link_id,
                "description": desc[:255] if "desc" in locals() else f"Payment link for {plan_name}",
                "amount": base_amt,
                "gst_percentage": gst_pct_q,
                "gst_amount": gst_amt,
                "total_amount": total_amt,
                "currency": currency,
                "payment_method": PaymentMethod.RAZORPAY,
                "status": TxnStatus.PENDING,
            },
        )
    except Exception as exc:
        logger.warning("Failed to record PaymentTransaction for %s: %s", link_id, exc)

    return {
        "payment_link": payment_url,
        "payment_link_id": link_id,
        "amount": float(price),
        "amount_paise": amount_in_paise,
        "currency": currency,
        "status": "created",
        "plan_name": plan_name,
        "plan_id": getattr(plan, "id", None),
    }


def verify_razorpay_payment(user, razorpay_order_id=None, razorpay_payment_id=None, razorpay_signature=None, razorpay_payment_link_id=None):
    key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
    is_live_key = key_id and key_secret and not str(key_id).startswith("rzp_test_CityNestMock")

    if is_live_key:
        if razorpay_order_id and not razorpay_payment_link_id:
            if not razorpay_signature:
                raise ValueError("Payment verification failed: Missing Razorpay signature.")
            import razorpay
            client = razorpay.Client(auth=(key_id, key_secret))
            client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": razorpay_order_id,
                    "razorpay_payment_id": razorpay_payment_id,
                    "razorpay_signature": razorpay_signature,
                }
            )
        elif razorpay_signature:
            import razorpay
            client = razorpay.Client(auth=(key_id, key_secret))
            client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": razorpay_order_id,
                    "razorpay_payment_id": razorpay_payment_id,
                    "razorpay_signature": razorpay_signature,
                }
            )
    elif key_id and key_secret and razorpay_signature and razorpay_order_id:
        try:
            import razorpay
            client = razorpay.Client(auth=(key_id, key_secret))
            client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": razorpay_order_id,
                    "razorpay_payment_id": razorpay_payment_id,
                    "razorpay_signature": razorpay_signature,
                }
            )
        except Exception as exc:
            logger.warning("Razorpay verification fallback: %s", exc)

    order_id_val = razorpay_order_id or user.razorpay_order_id or razorpay_payment_link_id or user.payment_link_id
    user.razorpay_order_id = order_id_val
    user.razorpay_payment_id = razorpay_payment_id
    user.razorpay_signature = razorpay_signature
    user.payment_status = PaymentStatus.PAID
    user.is_active = True
    user.save(update_fields=["razorpay_order_id", "razorpay_payment_id", "razorpay_signature", "payment_status", "is_active"])

    # Activate any pending UserSubscription in Subscriptions app
    try:
        from datetime import timedelta
        from Subscriptions.models import UserSubscription, SubscriptionStatus, BillingCycle
        from Enquiry.models import ContactRevealCredit

        now = timezone.now()
        pending_subs = UserSubscription.objects.select_related("plan").filter(
            user=user,
            status=SubscriptionStatus.PENDING_PAYMENT,
        )
        for psub in pending_subs:
            psub.status = SubscriptionStatus.ACTIVE
            psub.razorpay_order_id = order_id_val
            psub.razorpay_payment_id = razorpay_payment_id
            if razorpay_payment_link_id:
                psub.payment_link_id = razorpay_payment_link_id
            psub.started_at = now
            if psub.plan.billing_cycle == BillingCycle.LIFETIME:
                psub.expires_at = None
            else:
                dur_days = getattr(psub.plan, "duration_days", 30) or 30
                psub.expires_at = now + timedelta(days=dur_days)
            psub.save()

            # Sync user model dates
            user.plan_started_at = psub.started_at
            user.subscription_ends_at = psub.expires_at
            user.save(update_fields=["plan_started_at", "subscription_ends_at"])

            # Auto-activate & link pending property listings for this user under the activated subscription
            try:
                from Listings.models import PropertyListing
                from Listings.utils import calculate_end_of_day_expiry
                plan = psub.plan
                dur = getattr(plan, "listing_duration_days", None) or getattr(plan, "duration_days", 30) or 30
                p_listings = PropertyListing.objects.filter(
                    user=user.user_id,
                ).filter(
                    Q(payment_status="pending")
                    | Q(requires_payment=True)
                    | Q(user_subscription__isnull=True)
                )
                for pl in p_listings:
                    pl.user_subscription = psub
                    if not pl.selected_plan:
                        pl.selected_plan = plan
                        pl.selected_plan_name = plan.name
                        pl.selected_plan_price = plan.price
                    pl.payment_status = "paid" if getattr(plan, "price", 0) > 0 else "not_required"
                    pl.requires_payment = False
                    flds = ["user_subscription", "selected_plan", "selected_plan_name", "selected_plan_price", "payment_status", "requires_payment", "updated_at"]
                    if pl.moderation_status == "approved":
                        pl.is_active = True
                        if not pl.expires_at or pl.expires_at <= now:
                            pl.expires_at = calculate_end_of_day_expiry(now, dur)
                        flds.extend(["is_active", "expires_at"])
                    pl.save(update_fields=flds)
            except Exception as pl_err:
                logger.warning("Failed to link pending listings in verify_razorpay_payment: %s", pl_err)

            # Provision Contact Reveal Credits if applicable
            reveals = psub.effective_max_contact_reveals or 0
            if reveals > 0:
                credit, created = ContactRevealCredit.objects.get_or_create(
                    buyer=user,
                    defaults={"credits_total": reveals, "credits_used": 0},
                )
                if not created:
                    credit.credits_total += reveals
                    credit.save(update_fields=["credits_total", "updated_at"])

            # Also update PaymentTransaction in Payments app to SUCCESS
            try:
                from Payments.models import PaymentTransaction, PaymentStatus as TxnStatus
                search_id = razorpay_payment_link_id or user.payment_link_id or razorpay_order_id or user.razorpay_order_id
                if search_id:
                    for ptxn in PaymentTransaction.objects.filter(gateway_order_id=search_id):
                        ptxn.status = TxnStatus.SUCCESS
                        ptxn.save(update_fields=["status", "updated_at"])
            except Exception:
                pass
    except Exception as exc:
        logger.warning("Failed to activate UserSubscription for %s: %s", user.user_id, exc)

    return user


def sync_user_payment_status(user=None, payment_link_id=None, user_id=None):
    """
    Checks with Razorpay API if a user's pending payment link has been completed ('paid').
    If paid on Razorpay:
      - Marks user.payment_status = PAID
      - Clears user.payment_link and user.payment_link_id
      - Activates pending UserSubscription
      - Updates platform PaymentTransaction to SUCCESS
      - Triggers fulfillment and notification
    Returns: bool (True if paid/activated, False otherwise)
    """
    from .models import Admin, PaymentStatus, PlanTypes
    from decimal import Decimal
    import razorpay

    if not user:
        if user_id:
            user = (
                Admin.objects.filter(user_id=user_id).first()
                or (Admin.objects.filter(pk=int(user_id)).first() if str(user_id).isdigit() else None)
            )
        if not user and payment_link_id:
            user = Admin.objects.filter(payment_link_id=payment_link_id).first()

    # If user already paid and no pending link, return True
    if user and getattr(user, "payment_status", None) == PaymentStatus.PAID and not getattr(user, "payment_link", None):
        return True

    key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
    if not (key_id and key_secret) or str(key_id).startswith("rzp_test_CityNestMock"):
        return False

    link_id = payment_link_id or (getattr(user, "payment_link_id", None) if user else None)
    if not link_id and user:
        from Subscriptions.models import UserSubscription, SubscriptionStatus
        psub = UserSubscription.objects.filter(user=user, status=SubscriptionStatus.PENDING_PAYMENT).first()
        link_id = getattr(psub, "payment_link_id", None)
    if not link_id and user:
        from Payments.models import PaymentTransaction, PaymentStatus as TxnStatus
        ptxn = PaymentTransaction.objects.filter(user=user, status=TxnStatus.PENDING).order_by("-created_at").first()
        link_id = getattr(ptxn, "gateway_order_id", None)

    if not link_id or not str(link_id).startswith("plink_"):
        return False

    client = razorpay.Client(auth=(key_id, key_secret))
    pl = None
    try:
        pl = client.payment_link.fetch(link_id)
    except Exception as exc:
        logger.debug("Razorpay fetch payment link %s failed: %s", link_id, exc)
        return False

    if not pl:
        return False

    # If user was not resolved yet, check Razorpay notes or customer
    if not user:
        notes = pl.get("notes") or {}
        n_uid = notes.get("user_id")
        if n_uid:
            user = (
                Admin.objects.filter(user_id=n_uid).first()
                or (Admin.objects.filter(pk=int(n_uid)).first() if str(n_uid).isdigit() else None)
            )
        if not user:
            cust = pl.get("customer") or {}
            c_email = cust.get("email")
            c_phone = cust.get("contact")
            if c_email:
                user = Admin.objects.filter(email__iexact=c_email).first()
            if not user and c_phone:
                user = Admin.objects.filter(mobile_number__icontains=str(c_phone)[-10:]).first()

    status_val = str(pl.get("status", "")).lower()
    if status_val == "paid":
        payments = pl.get("payments") or []
        payment_id = payments[0].get("payment_id") if payments else f"pay_{link_id}"
        order_id = pl.get("order_id") or link_id

        if user:
            verify_razorpay_payment(
                user=user,
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                razorpay_payment_link_id=link_id,
            )
            user.payment_status = PaymentStatus.PAID
            user.payment_link = ""
            user.payment_link_id = ""
            user.is_active = True
            user.plan_type = PlanTypes.PAID
            user.save(update_fields=["payment_status", "payment_link", "payment_link_id", "is_active", "plan_type"])

            # Ensure pending UserSubscription is activated
            from Subscriptions.models import UserSubscription, SubscriptionStatus
            pending_subs = UserSubscription.objects.select_related("plan").filter(user=user, status=SubscriptionStatus.PENDING_PAYMENT)
            activated_sub = pending_subs.order_by("-id").first()
            if pending_subs.exists():
                pending_subs.update(
                    status=SubscriptionStatus.ACTIVE,
                    payment_link="",
                    payment_link_id="",
                    razorpay_payment_id=payment_id,
                )

            # Ensure PaymentTransaction is marked SUCCESS and fulfilled
            from Payments.models import PaymentTransaction, PaymentStatus as TxnStatus, PaymentPurpose, PaymentMethod
            from Payments.signals import fulfill_service
            txns = PaymentTransaction.objects.filter(gateway_order_id=link_id)
            if not txns.exists():
                txns = PaymentTransaction.objects.filter(reference_id=link_id)
            if not txns.exists() and order_id:
                txns = PaymentTransaction.objects.filter(gateway_order_id=order_id)
            resolved_pt = (
                getattr(activated_sub.plan, "plan_type", None)
                if activated_sub and getattr(activated_sub, "plan", None)
                else None
            ) or "SUBSCRIPTION"
            if txns.exists():
                for t in txns:
                    t.status = TxnStatus.SUCCESS
                    t.gateway_payment_id = payment_id
                    if not t.plan_type:
                        t.plan_type = resolved_pt
                    if activated_sub and not t.subscription_id:
                        t.subscription = activated_sub
                    t.save()
                    fulfill_service(t)
            else:
                amt = Decimal(str(pl.get("amount_paid", 0) / 100))
                new_txn = PaymentTransaction.objects.create(
                    user=user,
                    purpose=PaymentPurpose.SUBSCRIPTION,
                    plan_type=resolved_pt,
                    subscription=activated_sub,
                    reference_id=link_id,
                    gateway_order_id=link_id,
                    gateway_payment_id=payment_id,
                    amount=amt,
                    total_amount=amt,
                    status=TxnStatus.SUCCESS,
                    payment_method=PaymentMethod.RAZORPAY,
                )
                fulfill_service(new_txn)

            return True

    return False


def batch_get_users_activity_summary(users):
    """
    Computes a comprehensive Activity, Advertising & Engagement summary for a batch of users
    in bulk queries to avoid N+1 queries.

    Returns a dict mapping: user_id -> {
        'listings': {
            'total': int,
            'active': int,
            'pending': int,
            'sold_rented': int,
            'builder_projects': int,
            'service_listings': int,
            'active_service_listings': int,
        },
        'advertising': {
            'total_campaigns': int,
            'active_campaigns': int,
            'queued_campaigns': int,
            'expired_campaigns': int,
            'total_impressions': int,
            'total_clicks': int,
            'total_spend': float,
        },
        'interactions': {
            'inquiries_received': int,
            'unique_inquirers': int,
            'chat_threads_received': int,
            'unique_chat_buyers': int,
            'site_visits_received': int,
            'wishlist_saves': int,
            'contact_reveals_received': int,
            'service_bookings_received': int,
            'unique_buyers_interacted': int,
            'inquiries_submitted': int,
            'chat_threads_initiated': int,
            'unique_sellers_contacted': int,
            'contacts_unlocked': int,
            'service_bookings_made': int,
            'properties_wishlisted': int,
            'unique_users_interacted': int,
        }
    }
    """
    if not users:
        return {}

    user_list = [u for u in users if u]
    if not user_list:
        return {}

    results = {}
    for u in user_list:
        uid = getattr(u, "user_id", None) or str(u.pk)
        results[uid] = {
            "listings": {
                "total": 0,
                "active": 0,
                "pending": 0,
                "sold_rented": 0,
                "builder_projects": 0,
                "service_listings": 0,
                "active_service_listings": 0,
            },
            "advertising": {
                "total_campaigns": 0,
                "total_advertisements": 0,
                "total_ads": 0,
                "total_advertise_posted": 0,
                "total_advertisements_posted": 0,
                "active_campaigns": 0,
                "active_advertisements": 0,
                "active_ads": 0,
                "pending_campaigns": 0,
                "pending_advertisements": 0,
                "queued_campaigns": 0,
                "queued_advertisements": 0,
                "expired_campaigns": 0,
                "expired_advertisements": 0,
                "total_impressions": 0,
                "total_clicks": 0,
                "total_spend": 0.0,
            },
            "interactions": {
                "inquiries_received": 0,
                "unique_inquirers": 0,
                "chat_threads_received": 0,
                "unique_chat_buyers": 0,
                "site_visits_received": 0,
                "wishlist_saves": 0,
                "contact_reveals_received": 0,
                "service_bookings_received": 0,
                "unique_buyers_interacted": 0,
                "inquiries_submitted": 0,
                "chat_threads_initiated": 0,
                "unique_sellers_contacted": 0,
                "contacts_unlocked": 0,
                "service_bookings_made": 0,
                "properties_wishlisted": 0,
                "unique_users_interacted": 0,
            },
        }

    user_id_to_user = {}
    for u in user_list:
        uid = getattr(u, "user_id", None) or str(u.pk)
        user_id_to_user[uid] = u
        user_id_to_user[str(u.pk)] = u
        if getattr(u, "user_id", None):
            user_id_to_user[u.user_id] = u

    pk_to_user_id = {u.pk: (getattr(u, "user_id", None) or str(u.pk)) for u in user_list}
    email_to_user_id = {u.email.strip().lower(): (getattr(u, "user_id", None) or str(u.pk)) for u in user_list if getattr(u, "email", None)}
    mobile_to_user_id = {u.mobile_number.strip(): (getattr(u, "user_id", None) or str(u.pk)) for u in user_list if getattr(u, "mobile_number", None)}

    user_ids = list(user_id_to_user.keys())
    user_pks = list(pk_to_user_id.keys())

    # 1. Property Listings
    listing_id_to_user = {}
    try:
        from Listings.models import PropertyListing
        from django.db.models import Count

        listing_stats = (
            PropertyListing.objects.filter(user__in=user_ids)
            .values("user")
            .annotate(
                total=Count("id"),
                active=Count("id", filter=Q(is_active=True, moderation_status="approved")),
                pending=Count("id", filter=Q(moderation_status="pending")),
                sold_rented=Count("id", filter=Q(availability_status__in=["sold", "rented"])),
            )
        )
        for stat in listing_stats:
            uid_key = stat["user"]
            u_obj = user_id_to_user.get(uid_key)
            uid = getattr(u_obj, "user_id", None) or str(u_obj.pk) if u_obj else uid_key
            if uid in results:
                results[uid]["listings"]["total"] += stat["total"]
                results[uid]["listings"]["active"] += stat["active"]
                results[uid]["listings"]["pending"] += stat["pending"]
                results[uid]["listings"]["sold_rented"] += stat["sold_rented"]

        listing_rows = PropertyListing.objects.filter(user__in=user_ids).values_list("user", "listing_id")
        for u_id, l_id in listing_rows:
            if l_id:
                u_obj = user_id_to_user.get(u_id)
                canonical_uid = getattr(u_obj, "user_id", None) or str(u_obj.pk) if u_obj else u_id
                listing_id_to_user[l_id] = canonical_uid
    except Exception as e:
        logger.warning("Error fetching PropertyListing activity: %s", e)

    all_listing_ids = list(listing_id_to_user.keys())

    # 2. Builder Projects
    try:
        from Builder.models import BuilderProject
        from django.db.models import Count

        builder_stats = BuilderProject.objects.filter(builder_id__in=user_pks).values("builder_id").annotate(total=Count("id"))
        for b in builder_stats:
            uid = pk_to_user_id.get(b["builder_id"])
            if uid in results:
                results[uid]["listings"]["builder_projects"] = b["total"]
    except Exception as e:
        logger.warning("Error fetching BuilderProject activity: %s", e)

    # 3. Service Listings
    try:
        from ServiceProvider.models import ProviderServiceListing
        from django.db.models import Count

        sp_stats = (
            ProviderServiceListing.objects.filter(user_id__in=user_pks)
            .values("user_id")
            .annotate(
                total=Count("id"),
                active=Count("id", filter=Q(is_active=True) & (Q(status="approved") | Q(status="active"))),
            )
        )
        for s in sp_stats:
            uid = pk_to_user_id.get(s["user_id"])
            if uid in results:
                results[uid]["listings"]["service_listings"] = s["total"]
                results[uid]["listings"]["active_service_listings"] = s["active"]
    except Exception as e:
        logger.warning("Error fetching ProviderServiceListing activity: %s", e)

    # 4. Banner Campaigns and Property Requests ("Advertise with us")
    try:
        from ContentManagement.models import BannerCampaign, BannerQueueStatus
        from Listings.models import PropertyRequest

        today_date = timezone.localdate()

        ad_filters = Q(user_id__in=user_pks)
        if email_to_user_id:
            ad_filters |= Q(advertiser_email__in=list(email_to_user_id.keys()))

        campaigns = BannerCampaign.objects.filter(ad_filters)
        seen_banner_ids = {}
        for c in campaigns:
            uid = None
            if c.user_id and c.user_id in pk_to_user_id:
                uid = pk_to_user_id[c.user_id]
            elif c.advertiser_email and c.advertiser_email.strip().lower() in email_to_user_id:
                uid = email_to_user_id[c.advertiser_email.strip().lower()]

            if uid and uid in results:
                seen_banner_ids[c.id] = uid
                ad_res = results[uid]["advertising"]
                ad_res["total_campaigns"] += 1
                if c.queue_status == BannerQueueStatus.ACTIVE and c.is_active:
                    ad_res["active_campaigns"] += 1
                elif c.queue_status == BannerQueueStatus.QUEUED:
                    ad_res["queued_campaigns"] += 1
                elif c.queue_status == BannerQueueStatus.EXPIRED:
                    ad_res["expired_campaigns"] += 1

                ad_res["total_impressions"] += int(c.impressions_count or 0)
                ad_res["total_views"] = ad_res["total_impressions"]
                ad_res["totalViews"] = ad_res["total_impressions"]
                ad_res["views_count"] = ad_res["total_impressions"]
                ad_res["viewsCount"] = ad_res["total_impressions"]
                ad_res["total_clicks"] += int(c.clicks_count or 0)
                ad_res["totalClicks"] = ad_res["total_clicks"]
                ad_res["clicks_count"] = ad_res["total_clicks"]
                ad_res["clicksCount"] = ad_res["total_clicks"]
                ad_res["total_spend"] += float(c.plan_price or 0.0)

        # Also fetch user's PropertyRequests to count ad requests submitted
        pr_filters = Q(user_id__in=user_pks)
        if email_to_user_id:
            pr_filters |= Q(submitter_email__in=list(email_to_user_id.keys()))

        prop_requests = PropertyRequest.objects.filter(pr_filters).select_related("banner_campaign")
        for pr in prop_requests:
            uid = None
            if pr.user_id and pr.user_id in pk_to_user_id:
                uid = pk_to_user_id[pr.user_id]
            elif pr.submitter_email and pr.submitter_email.strip().lower() in email_to_user_id:
                uid = email_to_user_id[pr.submitter_email.strip().lower()]

            if uid and uid in results:
                ad_res = results[uid]["advertising"]
                linked_bid = pr.banner_campaign_id
                if not linked_bid or linked_bid not in seen_banner_ids:
                    ad_res["total_campaigns"] += 1
                    if pr.is_banner_posted or (pr.banner_campaign and pr.banner_campaign.queue_status == BannerQueueStatus.ACTIVE and pr.banner_campaign.is_active):
                        ad_res["active_campaigns"] += 1
                    elif pr.status == "pending":
                        ad_res["pending_campaigns"] += 1
                    elif pr.status in ("waitlisted",) or (pr.banner_campaign and pr.banner_campaign.queue_status == BannerQueueStatus.QUEUED):
                        ad_res["queued_campaigns"] += 1
                    elif pr.status == "expired" or (pr.banner_campaign and pr.banner_campaign.queue_status == BannerQueueStatus.EXPIRED):
                        ad_res["expired_campaigns"] += 1

                ad_res["total_spend"] += float(pr.amount_paid or 0.0)

        for uid in results:
            ad_res = results[uid]["advertising"]
            ad_res["total_advertisements"] = ad_res["total_campaigns"]
            ad_res["total_ads"] = ad_res["total_campaigns"]
            ad_res["total_advertise_posted"] = ad_res["total_campaigns"]
            ad_res["total_advertisements_posted"] = ad_res["total_campaigns"]
            ad_res["active_advertisements"] = ad_res["active_campaigns"]
            ad_res["active_ads"] = ad_res["active_campaigns"]
            ad_res["pending_advertisements"] = ad_res["pending_campaigns"]
            ad_res["queued_advertisements"] = ad_res["queued_campaigns"]
            ad_res["expired_advertisements"] = ad_res["expired_campaigns"]
    except Exception as e:
        logger.warning("Error fetching BannerCampaign and PropertyRequest activity: %s", e)

    # 5. Inquiries (Received & Submitted)
    user_unique_inquirers = {uid: set() for uid in results.keys()}
    user_unique_chat_counterparts = {uid: set() for uid in results.keys()}
    user_unique_buyers = {uid: set() for uid in results.keys()}
    buyer_unique_sellers = {uid: set() for uid in results.keys()}
    try:
        from Enquiry.models import Enquiry

        # Inquiries received on user listings (Selling side)
        if all_listing_ids:
            enquiries_qs = Enquiry.objects.filter(listing_id__in=all_listing_ids, is_deleted=False).values(
                "listing_id", "mobile", "email", "buyer_id", "enquiry_type"
            )
            for enq in enquiries_qs:
                lid = enq.get("listing_id")
                uid = listing_id_to_user.get(lid)
                if uid and uid in results:
                    results[uid]["interactions"]["inquiries_received"] += 1
                    if enq.get("enquiry_type") == "VISIT":
                        results[uid]["interactions"]["site_visits_received"] += 1
                    b_id = enq.get("buyer_id")
                    if b_id:
                        buyer_key = f"buyer_{b_id}"
                        inq_key = str(b_id)
                    elif enq.get("mobile"):
                        buyer_key = f"mobile_{str(enq['mobile']).strip()}"
                        inq_key = str(enq["mobile"]).strip()
                    elif enq.get("email"):
                        buyer_key = f"email_{str(enq['email']).strip().lower()}"
                        inq_key = str(enq["email"]).strip().lower()
                    else:
                        buyer_key = None
                        inq_key = None

                    if inq_key:
                        user_unique_inquirers[uid].add(inq_key)
                    if buyer_key:
                        user_unique_buyers[uid].add(buyer_key)

            for uid, inquirers in user_unique_inquirers.items():
                results[uid]["interactions"]["unique_inquirers"] = len(inquirers)

        # Inquiries submitted by buyer (Buying side)
        buyer_enquiries = list(
            Enquiry.objects.filter(buyer_id__in=user_pks, is_deleted=False)
            .values("buyer_id", "listing_id")
        )
        extra_lids = [be["listing_id"] for be in buyer_enquiries if be.get("listing_id") and be["listing_id"] not in listing_id_to_user]
        if extra_lids:
            from Listings.models import PropertyListing
            extra_map = dict(PropertyListing.objects.filter(listing_id__in=extra_lids).values_list("listing_id", "user"))
            listing_id_to_user.update(extra_map)

        for be in buyer_enquiries:
            uid = pk_to_user_id.get(be["buyer_id"])
            if uid and uid in results:
                results[uid]["interactions"]["inquiries_submitted"] += 1
                lid = be.get("listing_id")
                if lid:
                    s_uid = listing_id_to_user.get(lid)
                    if s_uid:
                        buyer_unique_sellers[uid].add(f"seller_{s_uid}")
                    else:
                        buyer_unique_sellers[uid].add(f"seller_listing_{lid}")
    except Exception as e:
        logger.warning("Error fetching Enquiry activity: %s", e)

    # 6. Property Chats
    try:
        from PropertyChat.models import PropertyChatThread

        # Chats received as seller
        seller_chats = PropertyChatThread.objects.filter(seller_id__in=user_pks).values("seller_id", "buyer_id")
        for sc in seller_chats:
            uid = pk_to_user_id.get(sc["seller_id"])
            if uid and uid in results:
                results[uid]["interactions"]["chat_threads_received"] += 1
                b_id = sc.get("buyer_id")
                if b_id:
                    user_unique_chat_counterparts[uid].add(f"buyer_{b_id}")
                    user_unique_buyers[uid].add(f"buyer_{b_id}")

        for uid, buyers in user_unique_chat_counterparts.items():
            results[uid]["interactions"]["unique_chat_buyers"] = len(buyers)

        # Chats initiated as buyer
        buyer_chats = list(PropertyChatThread.objects.filter(buyer_id__in=user_pks).values("buyer_id", "seller_id"))
        extra_seller_pks = [bc["seller_id"] for bc in buyer_chats if bc.get("seller_id") and bc["seller_id"] not in pk_to_user_id]
        if extra_seller_pks:
            from LoginAccess.models import Admin
            extra_seller_map = dict(Admin.objects.filter(pk__in=extra_seller_pks).values_list("pk", "user_id"))
            pk_to_user_id.update(extra_seller_map)

        for bc in buyer_chats:
            uid = pk_to_user_id.get(bc["buyer_id"])
            if uid and uid in results:
                results[uid]["interactions"]["chat_threads_initiated"] += 1
                s_id = bc.get("seller_id")
                if s_id:
                    s_uid = pk_to_user_id.get(s_id) or str(s_id)
                    buyer_unique_sellers[uid].add(f"seller_{s_uid}")
    except Exception as e:
        logger.warning("Error fetching PropertyChat activity: %s", e)

    # 7. Contact Phone Unlocks (Revealed Contacts)
    try:
        from Enquiry.models import RevealedContact

        # Times buyers unlocked this seller's contact details (Selling side)
        if all_listing_ids:
            reveals_rcvd = (
                RevealedContact.objects.filter(listing_id__in=all_listing_ids)
                .values("listing_id", "buyer_id")
            )
            for rc in reveals_rcvd:
                lid = rc.get("listing_id")
                uid = listing_id_to_user.get(lid)
                if uid and uid in results:
                    results[uid]["interactions"]["contact_reveals_received"] += 1
                    b_id = rc.get("buyer_id")
                    if b_id:
                        user_unique_buyers[uid].add(f"buyer_{b_id}")

        # Times this user unlocked other sellers' contact details (Buying side)
        reveals_made = list(
            RevealedContact.objects.filter(buyer_id__in=user_pks)
            .values("buyer_id", "listing_id")
        )
        extra_rc_lids = [rm["listing_id"] for rm in reveals_made if rm.get("listing_id") and rm["listing_id"] not in listing_id_to_user]
        if extra_rc_lids:
            from Listings.models import PropertyListing
            extra_map = dict(PropertyListing.objects.filter(listing_id__in=extra_rc_lids).values_list("listing_id", "user"))
            listing_id_to_user.update(extra_map)

        for rm in reveals_made:
            uid = pk_to_user_id.get(rm.get("buyer_id"))
            if uid and uid in results:
                results[uid]["interactions"]["contacts_unlocked"] += 1
                rc_lid = rm.get("listing_id")
                if rc_lid:
                    s_uid = listing_id_to_user.get(rc_lid)
                    if s_uid:
                        buyer_unique_sellers[uid].add(f"seller_{s_uid}")
                    else:
                        buyer_unique_sellers[uid].add(f"seller_listing_{rc_lid}")
    except Exception as e:
        logger.warning("Error fetching RevealedContact activity: %s", e)

    # 8. Service Provider Bookings
    try:
        from ServiceProvider.models import ServiceBooking

        # Bookings received as service provider (Offering/Selling side)
        provider_bookings = (
            ServiceBooking.objects.filter(provider__user_id__in=user_pks)
            .values("provider__user_id", "customer_id", "customer_mobile", "customer_email")
        )
        for pb in provider_bookings:
            uid = pk_to_user_id.get(pb.get("provider__user_id"))
            if uid and uid in results:
                results[uid]["interactions"]["service_bookings_received"] += 1
                c_id = pb.get("customer_id")
                c_mob = pb.get("customer_mobile")
                c_em = pb.get("customer_email")
                if c_id:
                    user_unique_buyers[uid].add(f"buyer_{c_id}")
                elif c_mob:
                    user_unique_buyers[uid].add(f"mobile_{str(c_mob).strip()}")
                elif c_em:
                    user_unique_buyers[uid].add(f"email_{str(c_em).strip().lower()}")

        # Bookings placed as customer (Buying/Booking side)
        customer_bookings = (
            ServiceBooking.objects.filter(customer_id__in=user_pks)
            .values("customer_id", "provider__user_id")
        )
        for cb in customer_bookings:
            uid = pk_to_user_id.get(cb.get("customer_id"))
            if uid and uid in results:
                results[uid]["interactions"]["service_bookings_made"] += 1
                prov_user_id = cb.get("provider__user_id")
                if prov_user_id:
                    buyer_unique_sellers[uid].add(f"provider_{prov_user_id}")
    except Exception as e:
        logger.warning("Error fetching ServiceBooking activity: %s", e)

    # 9. Wishlists
    try:
        from WishlistCompare.models import Wishlist
        from django.db.models import Count

        # Times this user wishlisted a property
        buyer_wishlists = Wishlist.objects.filter(user_id__in=user_pks).values("user_id").annotate(total=Count("id"))
        for bw in buyer_wishlists:
            uid = pk_to_user_id.get(bw["user_id"])
            if uid in results:
                results[uid]["interactions"]["properties_wishlisted"] = bw["total"]

        # Times user's listings were wishlisted by others
        if all_listing_ids:
            listing_wishlists = (
                Wishlist.objects.filter(listing__listing_id__in=all_listing_ids)
                .values("listing__listing_id")
                .annotate(total=Count("id"))
            )
            for lw in listing_wishlists:
                lid = lw["listing__listing_id"]
                uid = listing_id_to_user.get(lid)
                if uid and uid in results:
                    results[uid]["interactions"]["wishlist_saves"] += lw["total"]
    except Exception as e:
        logger.warning("Error fetching Wishlist activity: %s", e)

    # 10. Compute de-duplicated buyer, seller, and overall counterparty counts
    for uid in results:
        buyers_set = user_unique_buyers.get(uid, set())
        sellers_set = buyer_unique_sellers.get(uid, set())
        results[uid]["interactions"]["unique_buyers_interacted"] = len(buyers_set)
        results[uid]["interactions"]["unique_sellers_contacted"] = len(sellers_set)
        results[uid]["interactions"]["unique_users_interacted"] = len(buyers_set | sellers_set)

    return results


def get_user_activity_summary(user):
    """
    Returns the Activity & Engagement summary for a single user.
    """
    if not user:
        return {}
    uid = getattr(user, "user_id", None) or str(getattr(user, "pk", ""))
    batch = batch_get_users_activity_summary([user])
    return batch.get(uid, {})


def get_user_advertisements_metrics(user):
    """
    Computes total advertisements posted by an individual user across:
      1. PropertyRequest (Advertise with us requests)
      2. BannerCampaign (Sponsored promo banners)
    De-duplicates requests linked to a BannerCampaign so nothing is double-counted.
    Returns:
      {
          "total_advertisements": int,
          "active_advertisements": int,
          "pending_advertisements": int,
          "queued_advertisements": int,
          "expired_advertisements": int,
          "total_ads": int,
          "active_ads": int,
          "total_advertise_posted": int,
          "total_advertisements_posted": int,
          "advertisements_count": int,
          "ads_count": int,
      }
    """
    if not user:
        return {
            "total_advertisements": 0,
            "active_advertisements": 0,
            "pending_advertisements": 0,
            "queued_advertisements": 0,
            "expired_advertisements": 0,
            "total_ads": 0,
            "active_ads": 0,
            "total_advertise_posted": 0,
            "total_advertisements_posted": 0,
            "advertisements_count": 0,
            "ads_count": 0,
        }
    summary = get_user_activity_summary(user)
    ad_info = summary.get("advertising", {})
    total_ads = ad_info.get("total_campaigns", 0)
    active_ads = ad_info.get("active_campaigns", 0)
    pending_ads = ad_info.get("pending_campaigns", 0)
    queued_ads = ad_info.get("queued_campaigns", 0)
    expired_ads = ad_info.get("expired_campaigns", 0)

    return {
        "total_advertisements": total_ads,
        "active_advertisements": active_ads,
        "pending_advertisements": pending_ads,
        "queued_advertisements": queued_ads,
        "expired_advertisements": expired_ads,
        "total_ads": total_ads,
        "active_ads": active_ads,
        "total_advertise_posted": total_ads,
        "total_advertisements_posted": total_ads,
        "advertisements_count": total_ads,
        "ads_count": total_ads,
    }


def _normalize_user_role(role_val):
    if not role_val:
        return ""
    r = str(role_val).strip().upper().replace("-", "_").replace(" ", "_")
    if r in ("BUILDER_AGENT", "AGENT", "BUILDERAGENT", "AGENT_BROKER"):
        return "BUILDER_AGENT"
    if r in ("SERVICE_PROVIDER", "SERVICEPROVIDER"):
        return "SERVICE_PROVIDER"
    if r in ("BUILDER",):
        return "BUILDER"
    if r in ("OWNER",):
        return "OWNER"
    if r in ("BUYER",):
        return "BUYER"
    return r


def batch_get_users_items_and_interactions_breakdown(users, role_filtered: bool = True):
    """
    Batch-fetches all individual items created by users across:
      1. Property Listings (Listings.PropertyListing)
      2. Banner Campaigns / Advertisements (ContentManagement.BannerCampaign)
      3. Service Listings (ServiceProvider.ProviderServiceListing)
      4. Builder Projects (Builder.BuilderProject)
      5. Tagged Developer Projects for Builder Agents (BuilderProject linked via project units or co-broking)

    Role-tailored presentation:
      - OWNER: property_listings, banner_campaigns
      - BUILDER: builder_projects, banner_campaigns (and any direct property_listings)
      - BUILDER_AGENT: tagged_projects, property_listings (standalone & project units), banner_campaigns
      - SERVICE_PROVIDER: service_listings, banner_campaigns

    For every single item, computes itemized engagement and interaction metrics:
      - Property Listing: inquiries, site visits, chat threads, phone contact reveals,
        wishlist saves, unique buyers count, and recent interactions list.
      - Banner Campaign: impressions (views), clicks, CTR %, spend, and status.
      - Service Listing: total bookings, completed bookings, unique clients count,
        and recent booking snippets.
      - Builder Project: customer leads, chat threads, unique buyers count,
        and recent lead snippets.
      - Tagged Project: agent's posted units, approval status, and units interactions.

    Also aggregates overall created items count and de-duplicated counterparties for each user.
    Executes in a single pass of queries with no N+1 query patterns.
    """
    if not users:
        return {}

    # 1. Structure template for each user
    results = {}
    for u in users:
        uid = getattr(u, "user_id", None) or str(getattr(u, "pk", ""))
        results[uid] = {
            "user_id": uid,
            "name": getattr(u, "name", "") or "",
            "role": getattr(u, "role", "") or "",
            "email": getattr(u, "email", "") or "",
            "mobile_number": getattr(u, "mobile_number", "") or "",
            "summary": {
                "total_items_created": 0,
                "total_listings": 0,
                "total_banner_campaigns": 0,
                "total_service_listings": 0,
                "total_builder_projects": 0,
                "total_tagged_projects": 0,
                "total_interactions_received": 0,
                "unique_counterparties_count": 0,
            },
            "property_listings": [],
            "banner_campaigns": [],
            "service_listings": [],
            "builder_projects": [],
            "tagged_projects": [],
        }

    pk_to_uid = {}
    email_to_uid = {}
    user_lookup = {}
    for u in users:
        uid = getattr(u, "user_id", None) or str(getattr(u, "pk", ""))
        pk_to_uid[u.pk] = uid
        user_lookup[str(u.pk)] = uid
        user_lookup[uid] = uid
        if getattr(u, "user_id", None):
            user_lookup[u.user_id] = uid
        if getattr(u, "email", None) and str(u.email).strip():
            email_to_uid[u.email.strip().lower()] = uid

    user_ids_query = list(user_lookup.keys())

    # Containers for created items
    listings_by_user = defaultdict(list)
    listing_id_to_uid = {}
    listing_id_to_listing_obj = {}

    campaigns_by_user = defaultdict(list)

    services_by_user = defaultdict(list)
    service_pk_to_uid = {}
    service_listing_id_to_uid = {}

    projects_by_user = defaultdict(list)
    project_pk_to_uid = {}
    project_id_to_uid = {}
    project_pk_to_obj = {}

    # 2. Fetch Property Listings
    try:
        from Listings.models import PropertyListing
        props = (
            PropertyListing.objects.filter(user__in=user_ids_query)
            .select_related("builder_project")
            .prefetch_related("media_files")
            .order_by("-created_at")
        )
        for p in props:
            uid = user_lookup.get(p.user)
            if uid and uid in results:
                listings_by_user[uid].append(p)
                listing_id_to_listing_obj[p.listing_id] = p
                listing_id_to_uid[p.listing_id] = uid
    except Exception as e:
        logger.warning("Error fetching PropertyListings in item breakdown: %s", e)

    # 3. Fetch Banner Campaigns (Ads) and Property Requests
    try:
        from ContentManagement.models import BannerCampaign
        from Listings.models import PropertyRequest

        ad_q = Q(user_id__in=list(pk_to_uid.keys()))
        if email_to_uid:
            ad_q |= Q(advertiser_email__in=list(email_to_uid.keys()))
        camps = BannerCampaign.objects.filter(ad_q).order_by("-created_at")
        seen_banner_ids_per_user = defaultdict(set)
        for c in camps:
            uid = None
            if c.user_id and c.user_id in pk_to_uid:
                uid = pk_to_uid[c.user_id]
            elif c.advertiser_email and c.advertiser_email.strip().lower() in email_to_uid:
                uid = email_to_uid[c.advertiser_email.strip().lower()]
            if uid and uid in results:
                campaigns_by_user[uid].append(c)
                seen_banner_ids_per_user[uid].add(c.id)

        # Also fetch user's PropertyRequests
        pr_q = Q(user_id__in=list(pk_to_uid.keys()))
        if email_to_uid:
            pr_q |= Q(submitter_email__in=list(email_to_uid.keys()))
        prop_reqs = PropertyRequest.objects.filter(pr_q).select_related("banner_campaign").prefetch_related("media_files").order_by("-created_at")
        for pr in prop_reqs:
            uid = None
            if pr.user_id and pr.user_id in pk_to_uid:
                uid = pk_to_uid[pr.user_id]
            elif pr.submitter_email and pr.submitter_email.strip().lower() in email_to_uid:
                uid = email_to_uid[pr.submitter_email.strip().lower()]
            if uid and uid in results:
                if pr.banner_campaign_id and pr.banner_campaign_id in seen_banner_ids_per_user[uid]:
                    continue
                campaigns_by_user[uid].append(pr)
    except Exception as e:
        logger.warning("Error fetching BannerCampaigns and PropertyRequests in item breakdown: %s", e)

    # 4. Fetch Service Listings
    try:
        from ServiceProvider.models import ProviderServiceListing
        servs = ProviderServiceListing.objects.filter(user_id__in=list(pk_to_uid.keys())).prefetch_related("gallery_images").order_by("-created_at")
        for s in servs:
            uid = pk_to_uid.get(s.user_id)
            if uid and uid in results:
                services_by_user[uid].append(s)
                service_pk_to_uid[s.pk] = uid
                if s.listing_id:
                    service_listing_id_to_uid[s.listing_id] = uid
    except Exception as e:
        logger.warning("Error fetching ProviderServiceListing in item breakdown: %s", e)

    # 5. Fetch Builder Projects
    try:
        from Builder.models import BuilderProject
        projs = BuilderProject.objects.filter(builder_id__in=list(pk_to_uid.keys())).prefetch_related("media_files").order_by("-created_at")
        for pr in projs:
            uid = pk_to_uid.get(pr.builder_id)
            if uid and uid in results:
                projects_by_user[uid].append(pr)
                project_pk_to_uid[pr.pk] = uid
                project_pk_to_obj[pr.pk] = pr
                if pr.project_id:
                    project_id_to_uid[pr.project_id] = uid
    except Exception as e:
        logger.warning("Error fetching BuilderProject in item breakdown: %s", e)

    # 5b. Fetch Tagged Projects for Builder Agents
    agent_tagged_projects = defaultdict(list)
    agent_uids = [
        uid for uid, res in results.items()
        if _normalize_user_role(res.get("role")) == "BUILDER_AGENT"
    ]
    if agent_uids:
        agent_project_pks = set()
        for a_uid in agent_uids:
            for p in listings_by_user.get(a_uid, []):
                if p.builder_project_id:
                    agent_project_pks.add(p.builder_project_id)

        agent_pks = [u.pk for u in users if u.pk in pk_to_uid and pk_to_uid[u.pk] in agent_uids]
        agent_cobrokes = defaultdict(set)
        if agent_pks:
            try:
                from Builder.models import CoBrokingProject, CoBrokingStatus
                cb_rows = CoBrokingProject.objects.filter(
                    initiator_id__in=agent_pks, status=CoBrokingStatus.APPROVED
                ).values("initiator_id", "project_name")
                for cb in cb_rows:
                    a_uid = pk_to_uid.get(cb["initiator_id"])
                    if a_uid:
                        agent_cobrokes[a_uid].add(cb["project_name"])
            except Exception as e:
                logger.warning("Error querying CoBrokingProject for BuilderAgent: %s", e)

        all_cb_names = set().union(*agent_cobrokes.values()) if agent_cobrokes else set()
        tp_query = Q()
        if agent_project_pks:
            tp_query |= Q(id__in=list(agent_project_pks))
        if all_cb_names:
            tp_query |= Q(project_name__in=list(all_cb_names))

        if tp_query:
            try:
                from Builder.models import BuilderProject
                tagged_projs_qs = (
                    BuilderProject.objects.filter(tp_query)
                    .select_related("builder")
                    .order_by("-created_at")
                )
                for tp in tagged_projs_qs:
                    for a_uid in agent_uids:
                        has_units = any(p.builder_project_id == tp.id for p in listings_by_user.get(a_uid, []))
                        has_cobroke = tp.project_name in agent_cobrokes.get(a_uid, set())
                        if has_units or has_cobroke:
                            agent_tagged_projects[a_uid].append(tp)
            except Exception as e:
                logger.warning("Error querying tagged BuilderProjects: %s", e)


    # 6. Interaction buckets per item
    listing_inquiries = defaultdict(list)
    listing_chats = defaultdict(list)
    listing_reveals = defaultdict(list)
    listing_wishlists = defaultdict(int)
    listing_unique_buyers = defaultdict(set)

    service_bookings = defaultdict(list)
    service_unique_clients = defaultdict(set)

    project_leads = defaultdict(list)
    project_chats = defaultdict(list)
    project_unique_buyers = defaultdict(set)

    user_counterparties = defaultdict(set)

    all_listing_ids = list(listing_id_to_uid.keys())
    all_project_ids = list(project_id_to_uid.keys())
    all_service_pks = list(service_pk_to_uid.keys())
    all_proj_pks = list(project_pk_to_uid.keys())

    # 7. Query Inquiries
    if all_listing_ids:
        try:
            from Enquiry.models import Enquiry
            enqs = Enquiry.objects.filter(listing_id__in=all_listing_ids).order_by("-created_at")
            for eq in enqs:
                lid = eq.listing_id
                listing_inquiries[lid].append(eq)
                uid = listing_id_to_uid.get(lid)
                c_key = f"user_{eq.buyer_id}" if eq.buyer_id else (f"mobile_{eq.mobile}" if eq.mobile else (f"email_{eq.email}" if eq.email else f"inq_{eq.pk}"))
                listing_unique_buyers[lid].add(c_key)
                if uid:
                    user_counterparties[uid].add(c_key)
        except Exception as e:
            logger.warning("Error querying Enquiry interactions: %s", e)

    # 8. Query Chats (Listings & Builder Projects)
    all_chat_ids = all_listing_ids + all_project_ids
    if all_chat_ids:
        try:
            from PropertyChat.models import PropertyChatThread
            threads = PropertyChatThread.objects.filter(property_id__in=all_chat_ids).order_by("-created_at")
            for th in threads:
                pid = th.property_id
                c_key = f"user_{th.buyer_id}" if th.buyer_id else (f"mobile_{th.buyer_phone}" if th.buyer_phone else f"thread_{th.pk}")
                if pid in listing_id_to_uid:
                    listing_chats[pid].append(th)
                    listing_unique_buyers[pid].add(c_key)
                    uid = listing_id_to_uid[pid]
                    user_counterparties[uid].add(c_key)
                elif pid in project_id_to_uid:
                    project_chats[pid].append(th)
                    project_unique_buyers[pid].add(c_key)
                    uid = project_id_to_uid[pid]
                    user_counterparties[uid].add(c_key)
        except Exception as e:
            logger.warning("Error querying PropertyChatThread interactions: %s", e)

    # 9. Query Contact Reveals (Listings)
    if all_listing_ids:
        try:
            from Enquiry.models import RevealedContact
            reveals = RevealedContact.objects.filter(listing_id__in=all_listing_ids).order_by("-revealed_at")
            for rc in reveals:
                lid = rc.listing_id
                listing_reveals[lid].append(rc)
                c_key = f"user_{rc.buyer_id}" if rc.buyer_id else f"reveal_{rc.pk}"
                listing_unique_buyers[lid].add(c_key)
                uid = listing_id_to_uid.get(lid)
                if uid:
                    user_counterparties[uid].add(c_key)
        except Exception as e:
            logger.warning("Error querying RevealedContact interactions: %s", e)

    # 10. Query Wishlist Saves (Listings)
    if all_listing_ids:
        try:
            from WishlistCompare.models import Wishlist
            from django.db.models import Count
            wl_counts = Wishlist.objects.filter(listing__listing_id__in=all_listing_ids).values("listing__listing_id").annotate(total=Count("id"))
            for w in wl_counts:
                lid = w["listing__listing_id"]
                listing_wishlists[lid] = w["total"]

            wls = Wishlist.objects.filter(listing__listing_id__in=all_listing_ids).values("listing__listing_id", "user_id")
            for w in wls:
                lid = w["listing__listing_id"]
                u_id = w.get("user_id")
                if u_id:
                    c_key = f"user_{u_id}"
                    listing_unique_buyers[lid].add(c_key)
                    uid = listing_id_to_uid.get(lid)
                    if uid:
                        user_counterparties[uid].add(c_key)
        except Exception as e:
            logger.warning("Error querying Wishlist interactions: %s", e)

    # 11. Query Service Bookings (Service Listings)
    if all_service_pks:
        try:
            from ServiceProvider.models import ServiceBooking
            bookings = ServiceBooking.objects.filter(service_listing_id__in=all_service_pks).order_by("-created_at")
            for bk in bookings:
                s_pk = bk.service_listing_id
                service_bookings[s_pk].append(bk)
                c_key = f"user_{bk.customer_id}" if bk.customer_id else (f"mobile_{bk.customer_mobile}" if bk.customer_mobile else (f"email_{bk.customer_email}" if bk.customer_email else f"booking_{bk.pk}"))
                service_unique_clients[s_pk].add(c_key)
                uid = service_pk_to_uid.get(s_pk)
                if uid:
                    user_counterparties[uid].add(c_key)
        except Exception as e:
            logger.warning("Error querying ServiceBooking interactions: %s", e)

    # 12. Query Builder Leads (Builder Projects)
    if all_proj_pks:
        try:
            from Builder.models import BuilderLead
            leads = BuilderLead.objects.filter(project_id__in=all_proj_pks).order_by("-created_at")
            for ld in leads:
                p_pk = ld.project_id
                project_leads[p_pk].append(ld)
                c_key = f"user_{ld.buyer_id}" if ld.buyer_id else (f"mobile_{ld.mobile}" if ld.mobile else (f"email_{ld.email}" if ld.email else f"lead_{ld.pk}"))
                pr_obj = project_pk_to_obj.get(p_pk)
                pid = pr_obj.project_id if pr_obj else None
                if pid:
                    project_unique_buyers[pid].add(c_key)
                uid = project_pk_to_uid.get(p_pk)
                if uid:
                    user_counterparties[uid].add(c_key)
        except Exception as e:
            logger.warning("Error querying BuilderLead interactions: %s", e)

    # 13. Assemble itemized payload and summaries for each user
    for uid in results:
        user_prop_list = []
        user_camp_list = []
        user_serv_list = []
        user_proj_list = []
        total_interactions = 0

        # Assemble Property Listings
        for p in listings_by_user.get(uid, []):
            lid = p.listing_id
            inqs = listing_inquiries.get(lid, [])
            chats = listing_chats.get(lid, [])
            revs = listing_reveals.get(lid, [])
            wish_cnt = listing_wishlists.get(lid, 0)
            u_buyers = listing_unique_buyers.get(lid, set())

            inq_count = len(inqs)
            site_visits = sum(1 for eq in inqs if getattr(eq, "enquiry_type", "") == "VISIT")
            chat_count = len(chats)
            rev_count = len(revs)
            item_interactions = inq_count + chat_count + rev_count + wish_cnt
            total_interactions += item_interactions

            # Up to 5 latest interaction snippets
            recent_inq = [
                {
                    "interaction_id": f"inq_{eq.pk}",
                    "type": "inquiry",
                    "subtype": getattr(eq, "enquiry_type", "GENERAL"),
                    "name": getattr(eq, "name", "") or "Buyer",
                    "contact": getattr(eq, "mobile", "") or getattr(eq, "email", "") or "",
                    "status": getattr(eq, "status", "new"),
                    "created_at": eq.created_at.isoformat() if getattr(eq, "created_at", None) else None,
                }
                for eq in inqs[:3]
            ]
            recent_chats = [
                {
                    "interaction_id": f"chat_{th.pk}",
                    "type": "chat",
                    "subtype": "chat_thread",
                    "name": getattr(th, "buyer_name", "") or "Buyer",
                    "contact": getattr(th, "buyer_phone", "") or "",
                    "status": getattr(th, "status", "ACTIVE"),
                    "created_at": th.created_at.isoformat() if getattr(th, "created_at", None) else None,
                }
                for th in chats[:2]
            ]
            recent_revs = [
                {
                    "interaction_id": f"reveal_{rc.pk}",
                    "type": "contact_reveal",
                    "subtype": "phone_unlocked",
                    "name": getattr(getattr(rc, "buyer", None), "name", "") or "Buyer",
                    "contact": "",
                    "status": "unlocked",
                    "created_at": rc.revealed_at.isoformat() if getattr(rc, "revealed_at", None) else None,
                }
                for rc in revs[:2]
            ]
            recent_interactions = sorted(
                recent_inq + recent_chats + recent_revs,
                key=lambda x: x.get("created_at") or "",
                reverse=True
            )[:5]

            # Project-tagged unit indicators
            is_proj_unit = bool(p.builder_project_id is not None)
            tagged_p_id = getattr(getattr(p, "builder_project", None), "project_id", "") or ""
            tagged_p_name = getattr(getattr(p, "builder_project", None), "project_name", "") or ""
            builder_app_status = getattr(p, "builder_approval_status", "not_required") or "not_required"

            p_media = list(p.media_files.all()) if hasattr(p, "media_files") else []
            p_img = p_media[0].image.url if (p_media and p_media[0].image and hasattr(p_media[0].image, "url")) else ""
            p_imgs = [m.image.url for m in p_media if m.image and hasattr(m.image, "url")]

            user_prop_list.append({
                "item_type": "property_listing",
                "id": p.pk,
                "listing_id": p.listing_id,
                "title": p.listing_title or "",
                "image": p_img,
                "image_url": p_img,
                "cover_image": p_img,
                "cover_image_url": p_img,
                "thumbnail": p_img,
                "photo": p_img,
                "photo_url": p_img,
                "photos": p_imgs,
                "images": p_imgs,
                "listing_type": p.listing_type or "",
                "property_type": p.property_type or "",
                "city": p.city or "",
                "locality": p.locality or "",
                "full_address": p.full_address or "",
                "price": float(p.property_price or 0.0),
                "price_unit": p.price_unit or "",
                "status": p.moderation_status or "pending",
                "moderation_status": p.moderation_status or "pending",
                "availability_status": p.availability_status or "available",
                "verification_status": p.verification_status or "unverified",
                "is_active": bool(p.is_active),
                "is_project_unit": is_proj_unit,
                "tagged_project_id": tagged_p_id,
                "tagged_project_name": tagged_p_name,
                "builder_approval_status": builder_app_status,
                "views_count": int(p.views_count or 0),
                "created_at": p.created_at.isoformat() if getattr(p, "created_at", None) else None,
                "interactions": {
                    "inquiries_count": inq_count,
                    "leads_count": inq_count,
                    "site_visits_count": site_visits,
                    "chats_count": chat_count,
                    "contact_reveals_count": rev_count,
                    "wishlist_saves": wish_cnt,
                    "unique_buyers_count": len(u_buyers),
                    "total_interactions": item_interactions,
                    "recent_interactions": recent_interactions,
                },
            })

        # Assemble Banner Campaigns and Ad Requests
        for c in campaigns_by_user.get(uid, []):
            if hasattr(c, "request_id"):
                # PropertyRequest advertisement item
                spend = float(c.amount_paid or c.plan_price or 0.0)
                pr_media = list(c.media_files.all()) if hasattr(c, "media_files") else []
                pr_img = ""
                if getattr(c, "images_urls", None) and len(c.images_urls) > 0:
                    pr_img = c.images_urls[0]
                elif pr_media and pr_media[0].file and hasattr(pr_media[0].file, "url"):
                    pr_img = pr_media[0].file.url
                pr_imgs = list(getattr(c, "images_urls", []) or [])
                if not pr_imgs and pr_media:
                    pr_imgs = [m.file.url for m in pr_media if m.file and hasattr(m.file, "url")]

                user_camp_list.append({
                    "item_type": "property_request",
                    "id": c.pk,
                    "request_id": c.request_id,
                    "title": c.title or f"Advertisement #{c.request_id}",
                    "image": pr_img,
                    "image_url": pr_img,
                    "banner_image": pr_img,
                    "banner_image_url": pr_img,
                    "cover_image": pr_img,
                    "cover_image_url": pr_img,
                    "thumbnail": pr_img,
                    "photos": pr_imgs,
                    "images": pr_imgs,
                    "placement": "Homepage Banner",
                    "banner_plan": c.plan_name or "Standard",
                    "target_city": c.city or "",
                    "target_locality": c.locality or "",
                    "queue_status": "ACTIVE" if c.is_banner_posted else c.status.upper(),
                    "is_active": bool(c.is_banner_posted),
                    "start_date": str(c.publication_date) if c.publication_date else None,
                    "end_date": None,
                    "spend": spend,
                    "created_at": c.created_at.isoformat() if getattr(c, "created_at", None) else None,
                    "interactions": {
                        "impressions_count": 0,
                        "views_count": 0,
                        "clicks_count": 0,
                        "ctr_percentage": 0.0,
                        "callback_requests_count": 0,
                        "unique_callback_users": 0,
                        "enquiries_count": 0,
                        "total_interactions": 0,
                    },
                })
            else:
                from Enquiry.models import Enquiry
                from ContentManagement.models import AdCallbackRequest
                enquiries_count = Enquiry.objects.filter(listing_id=f"AD-{c.pk}", is_deleted=False).count()
                cb_qs = AdCallbackRequest.objects.filter(banner_id=c.pk)
                callback_requests_count = cb_qs.count()
                unique_cb_users = len({
                    (cb.buyer_id or cb.mobile) for cb in cb_qs.only("buyer_id", "mobile")
                })

                impressions = int(c.impressions_count or 0)
                clicks = int(c.clicks_count or 0)
                ctr = round((clicks / impressions * 100), 2) if impressions > 0 else 0.0
                spend = float(c.plan_price or 0.0)
                ad_interactions = impressions + clicks
                total_interactions += ad_interactions
                bc_img = c.banner_image.url if (getattr(c, "banner_image", None) and hasattr(c.banner_image, "url")) else ""

                user_camp_list.append({
                    "item_type": "banner_campaign",
                    "id": c.pk,
                    "title": c.title or "",
                    "image": bc_img,
                    "image_url": bc_img,
                    "banner_image": bc_img,
                    "banner_image_url": bc_img,
                    "cover_image": bc_img,
                    "cover_image_url": bc_img,
                    "thumbnail": bc_img,
                    "photos": [bc_img] if bc_img else [],
                    "images": [bc_img] if bc_img else [],
                    "placement": c.placement or "",
                    "banner_plan": c.banner_plan or "",
                    "target_city": c.target_city or "",
                    "target_locality": c.target_locality or "",
                    "queue_status": c.queue_status or "",
                    "is_active": bool(c.is_active),
                    "start_date": str(c.start_date) if c.start_date else None,
                    "end_date": str(c.end_date) if c.end_date else None,
                    "spend": spend,
                    "created_at": c.created_at.isoformat() if getattr(c, "created_at", None) else None,
                    "interactions": {
                        "impressions_count": impressions,
                        "views_count": impressions,
                        "clicks_count": clicks,
                        "ctr_percentage": ctr,
                        "callback_requests_count": callback_requests_count,
                        "unique_callback_users": unique_cb_users,
                        "enquiries_count": enquiries_count,
                        "total_interactions": ad_interactions,
                    },
                })

        # Assemble Service Listings
        for s in services_by_user.get(uid, []):
            b_list = service_bookings.get(s.pk, [])
            b_count = len(b_list)
            completed_b = sum(1 for b in b_list if str(getattr(b, "status", "")).lower() == "completed")
            u_clients = service_unique_clients.get(s.pk, set())
            total_interactions += b_count

            s_gallery = list(s.gallery_images.all()) if hasattr(s, "gallery_images") else []
            s_img = s.business_image.url if (s.business_image and hasattr(s.business_image, "url")) else (s_gallery[0].image.url if (s_gallery and s_gallery[0].image and hasattr(s_gallery[0].image, "url")) else "")
            s_imgs = []
            if s.business_image and hasattr(s.business_image, "url"):
                s_imgs.append(s.business_image.url)
            for g in s_gallery:
                if g.image and hasattr(g.image, "url") and g.image.url not in s_imgs:
                    s_imgs.append(g.image.url)

            recent_bookings = [
                {
                    "booking_id": getattr(b, "booking_id", f"BKG{b.pk}"),
                    "customer_name": getattr(b, "customer_name", "") or "Customer",
                    "customer_mobile": getattr(b, "customer_mobile", "") or "",
                    "status": getattr(b, "status", "pending"),
                    "created_at": b.created_at.isoformat() if getattr(b, "created_at", None) else None,
                }
                for b in b_list[:5]
            ]

            user_serv_list.append({
                "item_type": "service_listing",
                "id": s.pk,
                "listing_id": s.listing_id or "",
                "title": s.title or "",
                "image": s_img,
                "image_url": s_img,
                "cover_image": s_img,
                "cover_image_url": s_img,
                "thumbnail": s_img,
                "business_image": s_img,
                "business_image_url": s_img,
                "photos": s_imgs,
                "images": s_imgs,
                "provider_type": s.provider_type or "",
                "business_name": s.business_name or "",
                "city": s.city or "",
                "state": s.state or "",
                "price_starting": float(s.price_starting or 0.0),
                "price_unit": s.price_unit or "",
                "status": s.status or "pending_approval",
                "is_active": bool(s.is_active),
                "created_at": s.created_at.isoformat() if getattr(s, "created_at", None) else None,
                "interactions": {
                    "bookings_count": b_count,
                    "completed_bookings_count": completed_b,
                    "unique_clients_count": len(u_clients),
                    "total_interactions": b_count,
                    "recent_bookings": recent_bookings,
                },
            })

        # Assemble Builder Projects
        for pr in projects_by_user.get(uid, []):
            l_list = project_leads.get(pr.pk, [])
            c_list = project_chats.get(pr.project_id, [])
            leads_cnt = len(l_list)
            chats_cnt = len(c_list)
            proj_interactions = leads_cnt + chats_cnt
            u_buyers = project_unique_buyers.get(pr.project_id, set())
            total_interactions += proj_interactions

            pr_media = list(pr.media_files.all()) if hasattr(pr, "media_files") else []
            pr_cover = next((m for m in pr_media if getattr(m, "is_cover", False)), pr_media[0] if pr_media else None)
            pr_img = pr_cover.image.url if (pr_cover and pr_cover.image and hasattr(pr_cover.image, "url")) else ""
            pr_imgs = [m.image.url for m in pr_media if m.image and hasattr(m.image, "url")]

            recent_leads = [
                {
                    "lead_id": ld.pk,
                    "name": getattr(ld, "name", "") or "Lead",
                    "mobile": getattr(ld, "mobile", "") or "",
                    "preferred_bhk": getattr(ld, "preferred_bhk", "") or "",
                    "status": getattr(ld, "status", "new"),
                    "created_at": ld.created_at.isoformat() if getattr(ld, "created_at", None) else None,
                }
                for ld in l_list[:5]
            ]

            user_proj_list.append({
                "item_type": "builder_project",
                "id": pr.pk,
                "project_id": pr.project_id or "",
                "project_name": pr.project_name or "",
                "developer_name": pr.developer_name or "",
                "image": pr_img,
                "image_url": pr_img,
                "cover_image": pr_img,
                "cover_image_url": pr_img,
                "thumbnail": pr_img,
                "photos": pr_imgs,
                "images": pr_imgs,
                "project_type": pr.project_type or "",
                "project_status": pr.project_status or "",
                "city": pr.city or "",
                "locality": pr.locality or "",
                "min_price": float(pr.min_price or 0.0),
                "max_price": float(pr.max_price or 0.0),
                "is_rera_approved": bool(pr.is_rera_approved),
                "status": pr.moderation_status or "pending",
                "moderation_status": pr.moderation_status or "pending",
                "is_active": bool(pr.is_active),
                "created_at": pr.created_at.isoformat() if getattr(pr, "created_at", None) else None,
                "interactions": {
                    "leads_count": leads_cnt,
                    "chats_count": chats_cnt,
                    "unique_buyers_count": len(u_buyers),
                    "total_interactions": proj_interactions,
                    "recent_leads": recent_leads,
                },
            })

        # Assemble Tagged Projects for Builder Agents
        user_tagged_proj_list = []
        for tp in agent_tagged_projects.get(uid, []):
            agent_units = [p for p in listings_by_user.get(uid, []) if p.builder_project_id == tp.id]
            agent_units_data = []
            tp_units_interactions = 0
            for u in agent_units:
                u_inqs = listing_inquiries.get(u.listing_id, [])
                u_chats = listing_chats.get(u.listing_id, [])
                u_revs = listing_reveals.get(u.listing_id, [])
                u_wish = listing_wishlists.get(u.listing_id, 0)
                u_buyers = listing_unique_buyers.get(u.listing_id, set())

                u_inq_cnt = len(u_inqs)
                u_chat_cnt = len(u_chats)
                u_rev_cnt = len(u_revs)
                u_total = u_inq_cnt + u_chat_cnt + u_rev_cnt + u_wish
                tp_units_interactions += u_total

                u_media = list(u.media_files.all()) if hasattr(u, "media_files") else []
                u_img = u_media[0].image.url if (u_media and u_media[0].image and hasattr(u_media[0].image, "url")) else ""

                agent_units_data.append({
                    "listing_id": u.listing_id,
                    "title": u.listing_title or "",
                    "image": u_img,
                    "image_url": u_img,
                    "cover_image": u_img,
                    "thumbnail": u_img,
                    "bhk": u.noof_bhk or "",
                    "price": float(u.property_price or 0.0),
                    "price_unit": u.price_unit or "",
                    "builder_approval_status": getattr(u, "builder_approval_status", "pending") or "pending",
                    "moderation_status": u.moderation_status or "pending",
                    "is_active": bool(u.is_active),
                    "interactions": {
                        "inquiries_count": u_inq_cnt,
                        "chats_count": u_chat_cnt,
                        "contact_reveals_count": u_rev_cnt,
                        "wishlist_saves": u_wish,
                        "unique_buyers_count": len(u_buyers),
                        "total_interactions": u_total,
                    },
                })

            tp_media = list(tp.media_files.all()) if hasattr(tp, "media_files") else []
            tp_cover = next((m for m in tp_media if getattr(m, "is_cover", False)), tp_media[0] if tp_media else None)
            tp_img = tp_cover.image.url if (tp_cover and tp_cover.image and hasattr(tp_cover.image, "url")) else ""
            tp_imgs = [m.image.url for m in tp_media if m.image and hasattr(m.image, "url")]

            user_tagged_proj_list.append({
                "item_type": "tagged_project",
                "id": tp.pk,
                "project_id": tp.project_id or "",
                "project_name": tp.project_name or "",
                "developer_name": tp.developer_name or (getattr(tp.builder, "name", "") if getattr(tp, "builder", None) else "Developer"),
                "image": tp_img,
                "image_url": tp_img,
                "cover_image": tp_img,
                "cover_image_url": tp_img,
                "thumbnail": tp_img,
                "photos": tp_imgs,
                "images": tp_imgs,
                "city": tp.city or "",
                "locality": tp.locality or "",
                "project_type": tp.project_type or "",
                "project_status": tp.project_status or "",
                "is_rera_approved": bool(tp.is_rera_approved),
                "status": tp.moderation_status or "approved",
                "moderation_status": tp.moderation_status or "approved",
                "is_active": bool(tp.is_active),
                "my_units_count": len(agent_units),
                "my_units": agent_units_data,
                "total_agent_units_interactions": tp_units_interactions,
                "created_at": tp.created_at.isoformat() if getattr(tp, "created_at", None) else None,
            })

        # Role-tailored output formatting
        role_norm = _normalize_user_role(results[uid]["role"])
        user_counterparty_count = len(user_counterparties.get(uid, set()))

        if role_filtered:
            user_items_dict = {}
            user_summary = {
                "total_items_created": 0,
                "total_interactions_received": total_interactions,
                "unique_counterparties_count": user_counterparty_count,
            }

            if role_norm == "OWNER":
                user_items_dict["property_listings"] = user_prop_list
                user_items_dict["banner_campaigns"] = user_camp_list
                user_summary["total_listings"] = len(user_prop_list)
                user_summary["total_banner_campaigns"] = len(user_camp_list)
                user_summary["total_advertisements"] = len(user_camp_list)
                user_summary["total_ads"] = len(user_camp_list)
                user_summary["total_advertise_posted"] = len(user_camp_list)
                user_summary["total_advertisements_posted"] = len(user_camp_list)
                user_summary["total_items_created"] = len(user_prop_list) + len(user_camp_list)

            elif role_norm == "BUILDER":
                user_items_dict["builder_projects"] = user_proj_list
                user_items_dict["banner_campaigns"] = user_camp_list
                user_summary["total_builder_projects"] = len(user_proj_list)
                user_summary["total_banner_campaigns"] = len(user_camp_list)
                user_summary["total_advertisements"] = len(user_camp_list)
                user_summary["total_ads"] = len(user_camp_list)
                user_summary["total_advertise_posted"] = len(user_camp_list)
                user_summary["total_advertisements_posted"] = len(user_camp_list)
                tot = len(user_proj_list) + len(user_camp_list)
                if user_prop_list:
                    user_items_dict["property_listings"] = user_prop_list
                    user_summary["total_listings"] = len(user_prop_list)
                    tot += len(user_prop_list)
                user_summary["total_items_created"] = tot

            elif role_norm == "BUILDER_AGENT":
                user_items_dict["tagged_projects"] = user_tagged_proj_list
                user_items_dict["property_listings"] = user_prop_list
                user_items_dict["banner_campaigns"] = user_camp_list
                user_summary["total_tagged_projects"] = len(user_tagged_proj_list)
                user_summary["total_listings"] = len(user_prop_list)
                user_summary["total_banner_campaigns"] = len(user_camp_list)
                user_summary["total_advertisements"] = len(user_camp_list)
                user_summary["total_ads"] = len(user_camp_list)
                user_summary["total_advertise_posted"] = len(user_camp_list)
                user_summary["total_advertisements_posted"] = len(user_camp_list)
                user_summary["total_items_created"] = len(user_prop_list) + len(user_tagged_proj_list) + len(user_camp_list)

            elif role_norm == "SERVICE_PROVIDER":
                user_items_dict["service_listings"] = user_serv_list
                user_items_dict["banner_campaigns"] = user_camp_list
                user_summary["total_service_listings"] = len(user_serv_list)
                user_summary["total_banner_campaigns"] = len(user_camp_list)
                user_summary["total_advertisements"] = len(user_camp_list)
                user_summary["total_ads"] = len(user_camp_list)
                user_summary["total_advertise_posted"] = len(user_camp_list)
                user_summary["total_advertisements_posted"] = len(user_camp_list)
                user_summary["total_items_created"] = len(user_serv_list) + len(user_camp_list)

            else:
                tot = 0
                if user_prop_list:
                    user_items_dict["property_listings"] = user_prop_list
                    user_summary["total_listings"] = len(user_prop_list)
                    tot += len(user_prop_list)
                if user_camp_list:
                    user_items_dict["banner_campaigns"] = user_camp_list
                    user_summary["total_banner_campaigns"] = len(user_camp_list)
                    user_summary["total_advertisements"] = len(user_camp_list)
                    user_summary["total_ads"] = len(user_camp_list)
                    user_summary["total_advertise_posted"] = len(user_camp_list)
                    user_summary["total_advertisements_posted"] = len(user_camp_list)
                    tot += len(user_camp_list)
                if user_serv_list:
                    user_items_dict["service_listings"] = user_serv_list
                    user_summary["total_service_listings"] = len(user_serv_list)
                    tot += len(user_serv_list)
                if user_proj_list:
                    user_items_dict["builder_projects"] = user_proj_list
                    user_summary["total_builder_projects"] = len(user_proj_list)
                    tot += len(user_proj_list)
                if user_tagged_proj_list:
                    user_items_dict["tagged_projects"] = user_tagged_proj_list
                    user_summary["total_tagged_projects"] = len(user_tagged_proj_list)
                    tot += len(user_tagged_proj_list)
                user_summary["total_items_created"] = tot

            results[uid] = {
                "user_id": uid,
                "name": results[uid]["name"],
                "role": results[uid]["role"],
                "email": results[uid]["email"],
                "mobile_number": results[uid]["mobile_number"],
                "summary": user_summary,
                **user_items_dict,
            }
        else:
            tot_items = len(user_prop_list) + len(user_camp_list) + len(user_serv_list) + len(user_proj_list) + len(user_tagged_proj_list)
            results[uid]["summary"] = {
                "total_items_created": tot_items,
                "total_listings": len(user_prop_list),
                "total_banner_campaigns": len(user_camp_list),
                "total_advertisements": len(user_camp_list),
                "total_ads": len(user_camp_list),
                "total_advertise_posted": len(user_camp_list),
                "total_advertisements_posted": len(user_camp_list),
                "total_service_listings": len(user_serv_list),
                "total_builder_projects": len(user_proj_list),
                "total_tagged_projects": len(user_tagged_proj_list),
                "total_interactions_received": total_interactions,
                "unique_counterparties_count": user_counterparty_count,
            }
            results[uid]["property_listings"] = user_prop_list
            results[uid]["banner_campaigns"] = user_camp_list
            results[uid]["service_listings"] = user_serv_list
            results[uid]["builder_projects"] = user_proj_list
            results[uid]["tagged_projects"] = user_tagged_proj_list

    return results


def get_user_items_and_interactions_breakdown(user, role_filtered: bool = True):
    """
    Returns the complete created items and per-item interactions breakdown for a single user.
    """
    if not user:
        return {}
    uid = getattr(user, "user_id", None) or str(getattr(user, "pk", ""))
    batch = batch_get_users_items_and_interactions_breakdown([user], role_filtered=role_filtered)
    return batch.get(uid, {})





