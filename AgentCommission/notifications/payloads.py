def build_deal_status_payload(deal, event: str = "status_updated") -> dict:
    notification_type = "deal_created" if event == "created" else "deal_status_updated"
    action = "recorded" if event == "created" else f"now {deal.status.upper()}"
    agent_name = getattr(deal.agent, "name", None) or getattr(deal.agent, "user_id", "Agent")
    return {
        "notification_type": notification_type,
        "deal_id": deal.deal_id,
        "agent_name": agent_name,
        "property_title": deal.property_title,
        "deal_value": float(deal.deal_value),
        "agent_payout": float(deal.agent_payout),
        "status": deal.status,
        "message": f"Deal {deal.deal_id} for {deal.property_title} is {action}. Payout: Rs. {deal.agent_payout:,.2f}",
    }


def build_payout_payload(payout, event: str = "completed") -> dict:
    agent_name = getattr(payout.agent, "name", None) or getattr(payout.agent, "user_id", "Agent")
    if event == "reversed":
        msg = f"Payout {payout.payout_id} of Rs. {payout.amount:,.2f} has been REVERSED. Linked deals reverted to Approved."
        notif_type = "agent_payout_reversed"
    elif event == "failed":
        msg = f"Payout {payout.payout_id} of Rs. {payout.amount:,.2f} failed. Reason: {payout.remarks or 'Payment gateway issue'}."
        notif_type = "agent_payout_failed"
    elif event == "created":
        msg = f"New payout batch {payout.payout_id} for Rs. {payout.amount:,.2f} initiated."
        notif_type = "agent_payout_initiated"
    else:
        msg = f"Payout of Rs. {payout.amount:,.2f} processed via {payout.payment_method}. Ref: {payout.transaction_reference or 'N/A'}."
        notif_type = "agent_payout_completed"

    return {
        "notification_type": notif_type,
        "payout_id": payout.payout_id,
        "agent_name": agent_name,
        "amount": float(payout.amount),
        "status": payout.status,
        "reference": payout.transaction_reference or "N/A",
        "message": msg,
    }


# Backwards compatibility alias
build_payout_completed_payload = build_payout_payload


def build_rule_assigned_payload(rule, event: str = "assigned") -> dict:
    if rule.commission_type == "fixed" and rule.fixed_amount:
        rate_desc = f"Rs. {rule.fixed_amount:,.2f}"
    else:
        rate_desc = f"{rule.commission_rate_percentage}%"

    eff_date = rule.effective_from.strftime("%d/%m/%Y") if rule.effective_from else "Immediate"
    action_text = "created and assigned to you" if event == "created" else "updated"

    return {
        "notification_type": "agent_commission_rule_updated",
        "rule_id": rule.rule_id,
        "agent_id": rule.agent.user_id if rule.agent else None,
        "agent_name": rule.agent.name if rule.agent else None,
        "commission_type": str(rule.commission_type),
        "rate": float(rule.commission_rate_percentage) if rule.commission_type == "percent" else float(rule.fixed_amount or 0),
        "effective_from": rule.effective_from.isoformat() if rule.effective_from else None,
        "effective_to": rule.effective_to.isoformat() if rule.effective_to else None,
        "is_active": rule.is_active,
        "message": f"Your commission rule '{rule.name}' has been {action_text}. Rate: {rate_desc} (Effective: {eff_date}).",
    }
