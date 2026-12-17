def build_payment_success_payload(txn):
    amt = float(txn.total_amount or txn.amount or 0)
    purpose = txn.get_purpose_display() if hasattr(txn, "get_purpose_display") else str(txn.purpose or "Service")
    invoice = txn.invoice_number or "—"
    return {
        "event": "payment_success",
        "transaction_id": txn.transaction_id,
        "amount": amt,
        "purpose": purpose,
        "invoice_number": invoice,
        "title": "✅ Payment Received Successfully",
        "message": f"Payment of ₹{amt:,.2f} for {purpose} was successful. Invoice #{invoice} generated.",
        "action_url": f"/payments/invoice/{txn.transaction_id}",
    }


def build_payment_failed_payload(txn):
    amt = float(txn.total_amount or txn.amount or 0)
    purpose = txn.get_purpose_display() if hasattr(txn, "get_purpose_display") else str(txn.purpose or "Service")
    return {
        "event": "payment_failed",
        "transaction_id": txn.transaction_id,
        "amount": amt,
        "purpose": purpose,
        "title": "❌ Payment Failed",
        "message": f"Payment of ₹{amt:,.2f} for {purpose} could not be completed.",
        "action_url": "/dashboard",
    }


def build_refund_processed_payload(txn):
    refund = float(txn.refund_amount or 0)
    return {
        "event": "refund_processed",
        "transaction_id": txn.transaction_id,
        "refund_amount": refund,
        "title": "💰 Refund Processed",
        "message": f"Refund of ₹{refund:,.2f} for transaction {txn.transaction_id} has been initiated.",
        "action_url": "/dashboard",
    }
