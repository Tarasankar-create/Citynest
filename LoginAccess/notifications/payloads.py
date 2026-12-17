from datetime import timezone as tz
from django.utils import timezone


def build_base_metadata(user) -> dict:
    return {
        "user_id": user.user_id,
        "name": user.name,
        "email": user.email,
        "mobile_number": user.mobile_number,
        "role": user.role,
        "date_of_joining": user.date_of_joining.isoformat() if getattr(user, "date_of_joining", None) else None,
        "job_type": getattr(user, "job_type", None),
        "subscription_tier": user.plan_type,
        "payment_status": user.payment_status,
        "account_status": getattr(user, "account_status", "Active"),
        "city": getattr(user, "city", None),
        "locality": getattr(user, "locality", None),
        "tenant_id": user.tenant_id,
        "registered_at": user.registered_at.isoformat() if user.registered_at else None,
    }


def build_subscription_details(user) -> dict:
    now = timezone.now()

    trial_period = user.trial_ends_at.isoformat() if user.trial_ends_at else None

    if user.subscription_ends_at:
        expiry_date = user.subscription_ends_at.isoformat()
        delta = user.subscription_ends_at - now
        days_remaining = max(delta.days, 0)
        expiry_warning = days_remaining <= 7
    else:
        expiry_date = None
        days_remaining = None
        expiry_warning = False

    if user.plan_started_at and user.subscription_ends_at:
        billing_cycle = {
            "started_at": user.plan_started_at.isoformat(),
            "ends_at": user.subscription_ends_at.isoformat(),
        }
    elif user.plan_started_at and user.trial_ends_at:
        billing_cycle = {
            "started_at": user.plan_started_at.isoformat(),
            "trial_ends_at": user.trial_ends_at.isoformat(),
        }
    else:
        billing_cycle = None

    return {
        "plan_type": user.plan_type,
        "billing_cycle": billing_cycle,
        "trial_period": trial_period,
        "expiry_date": expiry_date,
        "days_remaining": days_remaining,
        "expiry_warning": expiry_warning,
    }


def build_user_welcome_payload(user) -> dict:
    payload = build_base_metadata(user)
    payload.update({
        "notification_type": "user_welcome",
        "greeting": f"Welcome to CityNest, {user.name}! Your account has been created successfully.",
        "message": (
            f"Hi {user.name}, thank you for registering with CityNest. "
            f"Your account is being set up. We are excited to have you on board!"
        ),
    })
    return payload


def build_admin_new_user_payload(user) -> dict:
    payload = build_base_metadata(user)
    payload.update({
        "notification_type": "admin_new_user",
        "full_name": user.name,
        "assigned_role": user.role,
        "new_user_id": user.user_id,
        "verification_status": user.verification_status,
        "message": (
            f"New user registered: {user.name} | Role: {user.role} | "
            f"User ID: {user.user_id} | Payment: {user.payment_status}"
        ),
    })
    return payload


def build_subscription_confirmation_payload(user) -> dict:
    payload = build_base_metadata(user)
    sub = build_subscription_details(user)

    if user.plan_type == "FREE":
        confirmation_message = (
            f"Hi {user.name}, you are on the FREE plan. "
            f"Your account is active."
            + (f" Your trial period ends on {user.trial_ends_at.strftime('%d %b %Y')}." if user.trial_ends_at else "")
        )
    elif user.plan_type == "PAID":
        ends = user.subscription_ends_at.strftime('%d %b %Y') if user.subscription_ends_at else "N/A"
        confirmation_message = (
            f"Hi {user.name}, your PAID subscription is confirmed. "
            f"Subscription valid until {ends}."
        )
    else:
        confirmation_message = f"Hi {user.name}, your account registration is complete."

    payload.update({
        "notification_type": "subscription_confirmation",
        "message": confirmation_message,
        **sub,
    })
    return payload


def build_subscription_expiry_alert_payload(user) -> dict:
    payload = build_base_metadata(user)
    sub = build_subscription_details(user)

    if sub["days_remaining"] is not None:
        if sub["expiry_warning"]:
            alert_message = (
                f"URGENT: {user.name}, your subscription expires in {sub['days_remaining']} day(s) "
                f"on {user.subscription_ends_at.strftime('%d %b %Y')}. Please renew soon."
            )
        else:
            alert_message = (
                f"{user.name}, your subscription expires on "
                f"{user.subscription_ends_at.strftime('%d %b %Y')} "
                f"({sub['days_remaining']} day(s) remaining)."
            )
    elif sub["trial_period"]:
        alert_message = (
            f"{user.name}, your trial period ends on "
            f"{user.trial_ends_at.strftime('%d %b %Y')}."
        )
    else:
        alert_message = f"{user.name}, no active subscription found."

    payload.update({
        "notification_type": "subscription_expiry_alert",
        "message": alert_message,
        **sub,
    })
    return payload


def build_agent_deletion_payload(log_entry) -> dict:
    return {
        "notification_type": "agent_account_deleted",
        "user_id": log_entry.user_id,
        "name": log_entry.name,
        "email": log_entry.email,
        "mobile_number": log_entry.mobile_number,
        "role": "CITY_NEST_AGENT",
        "deletion_reason": log_entry.reason,
        "deletion_notes": log_entry.notes or "",
        "deleted_by": str(log_entry.deleted_by) if log_entry.deleted_by else None,
        "deleted_at": log_entry.deleted_at.isoformat() if log_entry.deleted_at else None,
        "message": f"Agent account {log_entry.name} ({log_entry.user_id}) was deleted. Reason: {log_entry.reason}",
    }


def build_account_status_updated_payload(user) -> dict:
    payload = build_base_metadata(user)
    status_val = getattr(user, "account_status", "Active")
    reason = getattr(user, "suspension_reason", "")
    msg = f"Your CityNest account status has been updated to '{status_val}'."
    if reason:
        msg += f" Reason: {reason}"
    payload.update({
        "notification_type": "account_status_updated",
        "new_status": status_val,
        "reason": reason,
        "message": msg,
    })
    return payload


def build_kyc_verification_payload(user) -> dict:
    payload = build_base_metadata(user)
    v_status = getattr(user, "verification_status", "UNVERIFIED")
    is_ver = bool(getattr(user, "is_verified", False) or v_status == "VERIFIED")
    reason = getattr(user, "rejection_reason", None) or getattr(user, "suspension_reason", "")
    doc_fb = getattr(user, "document_feedback", {}) or {}
    rej_docs = [
        k.replace('_', ' ').title() for k, v in doc_fb.items()
        if isinstance(v, dict) and str(v.get("status", "")).upper() == "REJECTED"
    ]
    if rej_docs and not reason:
        reason = f"Documents rejected: {', '.join(rej_docs)}"

    try:
        from LoginAccess.digio_service import build_user_verification_badges
        badges = build_user_verification_badges(user)
    except Exception:
        badges = {}

    role_label = user.role.replace("_", " ").title() if getattr(user, "role", None) else "User"

    if is_ver:
        title = "Identity & Business Verified 🎉"
        msg = (
            f"Congratulations {user.name}! Your {role_label} account and credentials have been verified "
            f"via live registry. Your verified trust badge is now active, and you can post property listings."
        )
        if getattr(user, "role", "") == "SERVICE_PROVIDER":
            action_url = "/service-provider/dashboard"
        elif getattr(user, "role", "") == "BUILDER":
            action_url = "/builder/dashboard"
        else:
            action_url = "/listings/new"
    elif v_status == "REJECTED":
        title = "Verification Action Required ⚠️"
        msg = f"Hi {user.name}, your verification could not be completed. Reason: {reason or 'Credential verification failed'}. Please review your document details and resubmit."
        action_url = "/profile/verification"
    elif getattr(user, "_is_revocation", False) or getattr(user, "_was_previously_verified", False):
        title = "Verification Status Revoked ⚠️"
        msg = f"Hi {user.name}, your account verification status has been revoked. Reason: {reason or 'Verification revoked by administration'}. Please review your account details or contact support."
        action_url = "/profile/verification"
    elif v_status == "UNVERIFIED":
        title = "Verification Action Required ⚠️"
        msg = f"Hi {user.name}, your account is currently unverified. Reason: {reason or 'Documents require submission'}. Please complete verification in your profile."
        action_url = "/profile/verification"
    else:
        title = "Verification Documents Under Review ⏳"
        msg = f"Hi {user.name}, your verification request has been queued for review. You will receive an alert as soon as verification completes."
        action_url = "/profile/verification"

    payload.update({
        "notification_type": "kyc_verification_result",
        "title": title,
        "verification_status": v_status,
        "is_verified": is_ver,
        "reason": reason,
        "message": msg,
        "action_url": action_url,
        "badges": badges,
    })
    return payload


def build_payment_link_generated_payload(user) -> dict:
    payload = build_base_metadata(user)
    link = getattr(user, "payment_link", "") or ""
    link_id = getattr(user, "payment_link_id", "") or ""
    msg = f"Your profile is verified! An official payment link has been generated. Click to complete your payment: {link}"
    payload.update({
        "notification_type": "payment_link_generated",
        "payment_link": link,
        "payment_link_id": link_id,
        "message": msg,
    })
    return payload

