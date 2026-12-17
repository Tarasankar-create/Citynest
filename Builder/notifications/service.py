import logging
from LoginAccess.models import Admin
from LoginAccess.notifications.fcm import send_fcm_notification
from LoginAccess.notifications.webhooks import post_webhook
from .payloads import (
    build_new_project_admin_payload,
    build_new_builder_lead_payload,
    build_cobroking_submitted_payload,
    build_cobroking_status_updated_payload,
    build_project_verification_requested_payload,
    build_project_status_payload,
)

logger = logging.getLogger(__name__)


def _send_to_user(user, title: str, body: str, payload: dict):
    """
    Delivers one notification: resolves the category and action_url first, then sends push
    (every active device of the user, or all admins when user is None) carrying that action_url,
    then creates the in-app inbox row. Admin copies of project events link to the admin project view.
    """
    from LoginAccess.models import InAppNotification, NotificationType

    event_str = str(payload.get("notification_type") or payload.get("event") or "").lower()
    if "approved" in event_str or "rejected" in event_str or "verified" in event_str:
        notif_type = NotificationType.APPROVAL
    elif "lead" in event_str or "enquiry" in event_str:
        notif_type = NotificationType.LEAD
    elif "cobroking" in event_str:
        notif_type = NotificationType.DEAL
    else:
        notif_type = NotificationType.PROPERTY

    action_url = payload.get("action_url") or ""
    if not user and payload.get("project_id"):
        # Admin broadcast: open the project in admin review, never the builder's own page.
        action_url = f"/admin/builder/projects/{payload['project_id']}"

    push_payload = {**payload, "action_url": action_url, "type": str(notif_type)}

    try:
        post_webhook(payload)
    except Exception as exc:
        logger.exception("Webhook failed: %s", exc)

    try:
        if user:
            if getattr(user, "fcm_token", None) or user.device_push_tokens.filter(is_active=True).exists():
                try:
                    send_fcm_notification(getattr(user, "fcm_token", None), title, body, push_payload, user=user)
                except Exception as exc:
                    logger.exception("Push failed for user_pk=%s: %s", getattr(user, "pk", None), exc)
            InAppNotification.send_notification(
                recipient=user,
                title=title,
                message=body,
                notification_type=notif_type,
                action_url=action_url,
            )
        else:
            InAppNotification.broadcast_to_admins(
                title=title,
                message=body,
                notification_type=notif_type,
                action_url=action_url,
                send_push=True,
            )
    except Exception as exc:
        logger.exception("Failed creating InAppNotification in Builder service: %s", exc)


def dispatch_builder_notifications(entity_type: str, entity_pk: int, event: str) -> None:
    from Builder.models import BuilderProject, BuilderLead, CoBrokingProject

    if entity_type == "project":
        project = BuilderProject.objects.filter(pk=entity_pk).select_related("builder").first()
        if not project:
            return
        if event == "created":
            payload = build_new_project_admin_payload(project)
            # 1. Notify Creator
            if project.builder:
                # The creator's copy links to their own project page, not the admin review page.
                creator_url = build_project_status_payload(project, "created").get("action_url", "")
                _send_to_user(
                    project.builder,
                    "Project Created!",
                    f"Your project '{project.project_name}' ({project.project_id}) was submitted successfully.",
                    {**payload, "action_url": creator_url},
                )
            # 2. Broadcast to Admins
            _send_to_user(None, "New Project Submission", payload["message"], payload)

            # 3. If RERA document attached, notify Admins
            if getattr(project, "rera_certificate", None):
                _send_to_user(
                    None,
                    f"New RERA Document Uploaded: {project.project_name}",
                    f"Builder submitted RERA certificate for project '{project.project_name}' ({project.project_id}). Pending admin verification.",
                    payload,
                )

            # 4. If verification was requested, notify Admins
            if getattr(project, "request_verified_tag", False):
                verif_payload = build_project_verification_requested_payload(project)
                _send_to_user(None, "Project Verification Requested", verif_payload["message"], verif_payload)

        elif event == "verification_requested":
            verif_payload = build_project_verification_requested_payload(project)
            _send_to_user(None, "Project Verification Requested", verif_payload["message"], verif_payload)

        elif event in ("approved", "rejected", "needs_revision", "flagged", "published", "resubmitted", "renewed"):
            payload = build_project_status_payload(project, event)
            if event == "resubmitted":
                if project.builder:
                    _send_to_user(project.builder, "Project Resubmitted", payload["message"], payload)
                _send_to_user(None, "Project Resubmitted for Review", f"Project '{project.project_name}' was resubmitted for admin review.", payload)
            elif event == "needs_revision":
                rev_msg = project.admin_message or payload.get("message") or f"Project '{project.project_name}' requires revision."
                if project.builder:
                    _send_to_user(project.builder, "Action Required: Project Modifications Requested", rev_msg, payload)
                _send_to_user(None, "Project Revision Requested", f"Project '{project.project_name}' ({project.project_id}) was flagged for revision by admin.", payload)
            elif event == "published":
                if project.builder:
                    _send_to_user(project.builder, "Project Live on Marketplace!", payload["message"], payload)
                _send_to_user(None, "Project Live on Marketplace", f"Project '{project.project_name}' ({project.project_id}) is now active and published.", payload)
            elif event == "renewed":
                if project.builder:
                    _send_to_user(project.builder, "Project Renewed Successfully 🎉", payload["message"], payload)
                _send_to_user(None, "Project Renewed", f"Project '{project.project_name}' ({project.project_id}) was renewed successfully.", payload)
            elif event == "approved":
                if getattr(project, "requires_payment", False):
                    appr_title = "Special Offer: Project Approved! 🏷️" if getattr(project, "is_plan_overridden", False) else "Project Approved — Payment Required 💳"
                else:
                    appr_title = "Project Approved & Live 🎉"
                if project.builder:
                    _send_to_user(project.builder, appr_title, payload["message"], payload)
                _send_to_user(None, "Project Approved", f"Project '{project.project_name}' ({project.project_id}) was approved by admin.", payload)
            elif event == "flagged":
                flag_msg = payload.get("message") or f"Project '{project.project_name}' was flagged by admin."
                if project.builder:
                    _send_to_user(project.builder, "Project Flagged", flag_msg, payload)
                _send_to_user(None, "Project Flagged", f"Project '{project.project_name}' ({project.project_id}) was flagged. Reason: {project.rejection_reason or project.admin_message or 'Not specified'}.", payload)
            elif event == "rejected":
                rej_msg = project.rejection_reason or payload.get("message") or f"Project '{project.project_name}' was rejected."
                if project.builder:
                    _send_to_user(project.builder, "Project Rejected", rej_msg, payload)
                _send_to_user(None, "Project Rejected", f"Project '{project.project_name}' ({project.project_id}) was rejected by admin. Reason: {project.rejection_reason or 'Moderation rejected'}.", payload)
            else:
                if project.builder:
                    _send_to_user(project.builder, f"Project {event.title()}!", payload["message"], payload)
                _send_to_user(None, f"Project {event.title()}", f"Project '{project.project_name}' was updated ({event}).", payload)

    elif entity_type == "lead":
        lead = BuilderLead.objects.filter(pk=entity_pk).select_related("project__builder", "builder").first()
        if not lead:
            return
        payload = build_new_builder_lead_payload(lead)
        # 1. Notify Builder
        recipient_builder = lead.builder or (lead.project.builder if lead.project else None)
        if recipient_builder:
            _send_to_user(recipient_builder, "New Enquiry Received", payload["message"], payload)
        # 2. Notify Admins
        admins = Admin.objects.filter(role="ADMIN", is_active=True)
        for admin_user in admins.iterator():
            _send_to_user(admin_user, "New Developer Lead", payload["message"], payload)

    elif entity_type == "cobroking":
        cobrok = CoBrokingProject.objects.filter(pk=entity_pk).select_related("initiator").first()
        if not cobrok:
            return
        if event == "submitted":
            payload = build_cobroking_submitted_payload(cobrok)
            admins = Admin.objects.filter(role="ADMIN", is_active=True)
            for admin_user in admins.iterator():
                _send_to_user(admin_user, "New Co-Broking Application", payload["message"], payload)
        elif event == "status_updated":
            payload = build_cobroking_status_updated_payload(cobrok)
            _send_to_user(cobrok.initiator, "Co-Broking Status Update", payload["message"], payload)
