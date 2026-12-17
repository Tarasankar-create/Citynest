import logging
import threading
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils import timezone

logger = logging.getLogger(__name__)


def generate_receipt_html(txn, user) -> str:
    """Builds a responsive, modern HTML receipt invoice for CityNest payments."""
    user_name = getattr(user, "name", "Valued Customer")
    user_email = getattr(user, "email", "")
    date_str = txn.created_at.strftime("%d %b %Y, %I:%M %p") if txn.created_at else timezone.now().strftime("%d %b %Y, %I:%M %p")
    purpose_label = txn.get_purpose_display() if hasattr(txn, "get_purpose_display") else str(txn.purpose)
    description = txn.description or purpose_label
    total = float(txn.total_amount or txn.amount or 0)
    base_amount = float(txn.amount or total)
    gst = float(getattr(txn, "gst_amount", 0) or 0)
    tax_rows = ""
    if gst > 0:
        tax_rows = f"""
        <tr>
            <td style="padding: 8px 0; color: #64748b; font-size: 14px;">GST (18%)</td>
            <td style="padding: 8px 0; color: #334155; font-size: 14px; text-align: right; font-weight: 500;">₹{gst:,.2f}</td>
        </tr>
        """

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <title>Payment Receipt - {txn.transaction_id}</title>
    </head>
    <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #f8fafc; margin: 0; padding: 24px;">
        <div style="max-width: 580px; margin: auto; background-color: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05);">
            <!-- Header -->
            <div style="background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%); padding: 32px; text-align: center;">
                <h1 style="color: #ffffff; margin: 0; font-size: 26px; font-weight: 800; letter-spacing: -0.5px;">CityNest</h1>
                <p style="color: #94a3b8; margin: 6px 0 0 0; font-size: 14px;">Official Payment Receipt & Tax Invoice</p>
            </div>

            <!-- Status Banner -->
            <div style="background-color: #ecfdf5; border-bottom: 1px solid #d1fae5; padding: 14px 28px; display: flex; align-items: center; justify-content: space-between;">
                <span style="color: #065f46; font-size: 14px; font-weight: 600;">Status: Paid & Verified</span>
                <span style="background-color: #10b981; color: #ffffff; font-size: 11px; font-weight: 700; padding: 3px 10px; border-radius: 9999px; text-transform: uppercase;">SUCCESS</span>
            </div>

            <!-- Receipt Body -->
            <div style="padding: 28px;">
                <div style="margin-bottom: 24px;">
                    <p style="margin: 0; color: #64748b; font-size: 13px;">Billed To</p>
                    <h3 style="margin: 4px 0 0 0; color: #0f172a; font-size: 17px;">{user_name}</h3>
                    <p style="margin: 2px 0 0 0; color: #64748b; font-size: 14px;">{user_email}</p>
                </div>

                <!-- Meta Table -->
                <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px; background-color: #f8fafc; border-radius: 8px; padding: 12px;">
                    <tr>
                        <td style="padding: 10px 14px; color: #64748b; font-size: 13px;">Transaction ID</td>
                        <td style="padding: 10px 14px; color: #0f172a; font-size: 13px; font-weight: 600; text-align: right;">{txn.transaction_id}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 14px; color: #64748b; font-size: 13px;">Invoice Number</td>
                        <td style="padding: 10px 14px; color: #0f172a; font-size: 13px; font-weight: 600; text-align: right;">{txn.invoice_number or "—"}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 14px; color: #64748b; font-size: 13px;">Date & Time</td>
                        <td style="padding: 10px 14px; color: #0f172a; font-size: 13px; text-align: right;">{date_str}</td>
                    </tr>
                </table>

                <!-- Line Items -->
                <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px;">
                    <thead>
                        <tr style="border-bottom: 2px solid #e2e8f0;">
                            <th style="padding: 10px 0; text-align: left; color: #475569; font-size: 13px; text-transform: uppercase;">Description</th>
                            <th style="padding: 10px 0; text-align: right; color: #475569; font-size: 13px; text-transform: uppercase;">Amount</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr style="border-bottom: 1px solid #f1f5f9;">
                            <td style="padding: 14px 0; color: #0f172a; font-size: 14px; font-weight: 500;">
                                {purpose_label}
                                <div style="color: #64748b; font-size: 12px; margin-top: 4px;">{description}</div>
                            </td>
                            <td style="padding: 14px 0; color: #0f172a; font-size: 14px; font-weight: 600; text-align: right;">₹{base_amount:,.2f}</td>
                        </tr>
                        {tax_rows}
                        <tr style="border-top: 2px solid #e2e8f0;">
                            <td style="padding: 14px 0; color: #0f172a; font-size: 16px; font-weight: 700;">Total Paid</td>
                            <td style="padding: 14px 0; color: #0284c7; font-size: 18px; font-weight: 800; text-align: right;">₹{total:,.2f}</td>
                        </tr>
                    </tbody>
                </table>

                <!-- Action Button -->
                <div style="text-align: center; margin: 32px 0 16px 0;">
                    <a href="https://citynest.in/dashboard" style="background-color: #0284c7; color: #ffffff; text-decoration: none; padding: 13px 32px; border-radius: 8px; font-weight: 600; font-size: 14px; display: inline-block;">
                        Go to My Dashboard
                    </a>
                </div>

                <p style="color: #94a3b8; font-size: 12px; text-align: center; margin-top: 24px; line-height: 1.5;">
                    This is an electronically generated invoice and does not require a physical signature.<br/>
                    CityNest Real Estate Platform, Bhubaneswar, Odisha.
                </p>
            </div>
        </div>
    </body>
    </html>
    """


def send_payment_receipt_email(txn, user=None, async_send: bool = True) -> bool:
    """
    Sends an automated, branded HTML receipt email to the paying user.
    Checks user notification preferences before sending.
    """
    target_user = user or txn.user
    if not target_user:
        return False

    recipient_email = getattr(target_user, "email", None)
    if not recipient_email:
        return False

    # Check notification preference
    try:
        from LoginAccess.models import UserNotificationPreference
        prefs = getattr(target_user, "notification_preferences", None) or UserNotificationPreference.objects.filter(user=target_user).first()
        if prefs and not prefs.allows("email", "payment"):
            logger.info("Receipt email suppressed by user preference for user=%s", target_user.pk)
            return False
    except Exception as pref_err:
        logger.debug("Failed checking email preference: %s", pref_err)

    total = float(txn.total_amount or txn.amount or 0)
    purpose_label = txn.get_purpose_display() if hasattr(txn, "get_purpose_display") else str(txn.purpose or "Payment")
    subject = f"Payment Receipt: ₹{total:,.2f} for {purpose_label} [Txn: {txn.transaction_id}]"
    html_content = generate_receipt_html(txn, target_user)
    plain_text = f"Payment Receipt\n\nTransaction ID: {txn.transaction_id}\nInvoice: {txn.invoice_number or '—'}\nAmount: ₹{total:,.2f}\nStatus: Paid & Verified\n\nThank you for choosing CityNest."
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "CityNest <no-reply@citynest.in>")

    def _deliver():
        try:
            msg = EmailMultiAlternatives(
                subject=subject,
                body=plain_text,
                from_email=from_email,
                to=[recipient_email],
            )
            msg.attach_alternative(html_content, "text/html")
            msg.send(fail_silently=True)
            logger.info("Payment receipt email sent to %s for Txn %s", recipient_email, txn.transaction_id)
        except Exception as exc:
            logger.warning("Failed sending payment receipt email for Txn %s: %s", txn.transaction_id, exc)

    if async_send:
        threading.Thread(target=_deliver, daemon=True).start()
        return True
    else:
        _deliver()
        return True
