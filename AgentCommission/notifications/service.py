import logging
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from .payloads import (
    build_deal_status_payload,
    build_payout_payload,
    build_payout_completed_payload,
    build_rule_assigned_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(user, title: str, body: str, payload: dict):
    # 1. In-App Notification Inbox (Bell Icon)
    try:
        from LoginAccess.models import InAppNotification, NotificationType
        InAppNotification.send_notification(
            recipient=user,
            title=title,
            message=body,
            notification_type=NotificationType.DEAL,
            priority="HIGH",
            action_url="/agent/earnings",
            metadata=payload,
        )
    except Exception as exc:
        logger.debug("InAppNotification creation skipped/failed: %s", exc)

    # 2. Push notification via FCM
    if getattr(user, "fcm_token", None):
        try:
            send_fcm_notification(user.fcm_token, title, body, payload)
        except Exception as exc:
            logger.exception("FCM failed for user_pk=%s: %s", user.pk, exc)

    # 3. Webhook dispatch
    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed: %s", exc)


def dispatch_commission_notifications(entity_type: str, entity_pk: int, event: str) -> None:
    from AgentCommission.models import CommissionDeal, AgentPayout, CommissionRule

    if entity_type == "deal":
        deal = CommissionDeal.objects.filter(pk=entity_pk).select_related("agent").first()
        if not deal or not deal.agent:
            return
        payload = build_deal_status_payload(deal, event)
        title = "New Deal Commission Recorded" if event == "created" else "Commission Deal Update"
        _send_to_user(deal.agent, title, payload["message"], payload)

    elif entity_type == "payout":
        payout = AgentPayout.objects.filter(pk=entity_pk).select_related("agent").first()
        if not payout or not payout.agent:
            return
        payload = build_payout_payload(payout, event)
        titles = {
            "completed": "Agent Payout Processed",
            "reversed": "Agent Payout Reversed",
            "failed": "Agent Payout Failed",
            "created": "Agent Payout Initiated",
        }
        title = titles.get(event, "Agent Payout Update")
        _send_to_user(payout.agent, title, payload["message"], payload)

    elif entity_type == "rule":
        rule = CommissionRule.objects.filter(pk=entity_pk).select_related("agent").first()
        if not rule or not rule.agent:
            return
        payload = build_rule_assigned_payload(rule, event)
        title = "Commission Rule Assigned" if event == "created" else "Commission Rule Updated"
        _send_to_user(rule.agent, title, payload["message"], payload)
