def build_new_loan_application_payload(app) -> dict:
    bank_name = app.bank.bank_name if app.bank else "General Home Loan"
    return {
        "notification_type": "new_loan_application_admin",
        "application_id": app.application_id,
        "applicant_name": app.applicant_name,
        "mobile": app.mobile,
        "bank_name": bank_name,
        "loan_amount": float(app.loan_amount_required),
        "city": app.city,
        "message": f"New Loan Application {app.application_id} for ₹{app.loan_amount_required:,.2f} from {app.applicant_name} ({app.mobile}) - {bank_name}.",
    }


def build_loan_status_updated_payload(app) -> dict:
    return {
        "notification_type": "loan_status_updated_customer",
        "application_id": app.application_id,
        "applicant_name": app.applicant_name,
        "status": app.status,
        "message": f"Your Home Loan Application {app.application_id} status is now: {app.get_status_display().upper()}.",
    }
