import re
from HomeLoans.models import BankPartner


def calculate_home_loan_emi(text, principal_override=None):
    """
    Parses loan details from text or overrides, calculates monthly EMI,
    total interest, and pulls live bank partner interest rates.
    """
    lowered = text.lower() if text else ""

    # 1. Determine Loan Principal (P)
    principal = None
    if principal_override:
        try:
            principal = float(principal_override)
        except (ValueError, TypeError):
            pass

    if not principal:
        cr_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:cr|crore|crores)", lowered)
        lakh_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lac|lacs|l)", lowered)
        k_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:k|thousand)", lowered)
        num_match = re.search(r"₹?\s*(\d{5,10})", lowered)

        if cr_match:
            principal = float(cr_match.group(1)) * 10000000
        elif lakh_match:
            principal = float(lakh_match.group(1)) * 100000
        elif k_match:
            principal = float(k_match.group(1)) * 1000
        elif num_match:
            principal = float(num_match.group(1))
        else:
            principal = 5000000.0  # Default ₹50 Lakhs demo

    # 2. Determine Annual Interest Rate (R)
    rate_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", lowered)
    if rate_match:
        annual_rate = float(rate_match.group(1))
    else:
        # Default average bank rate or from best bank partner
        best_bank = BankPartner.objects.order_by("interest_rate_min").first()
        annual_rate = float(best_bank.interest_rate_min) if best_bank else 8.50

    # 3. Determine Tenure in Years (N)
    tenure_match = re.search(r"(\d+)\s*(?:year|years|yr|yrs)", lowered)
    tenure_years = int(tenure_match.group(1)) if tenure_match else 20

    # Sanity checks
    if tenure_years < 1:
        tenure_years = 1
    elif tenure_years > 30:
        tenure_years = 30

    # EMI Calculation: E = P * r * (1 + r)^n / ((1 + r)^n - 1)
    monthly_rate = (annual_rate / 12) / 100
    num_months = tenure_years * 12

    if monthly_rate > 0:
        factor = (1 + monthly_rate) ** num_months
        monthly_emi = principal * (monthly_rate * factor) / (factor - 1)
    else:
        monthly_emi = principal / num_months

    total_amount = monthly_emi * num_months
    total_interest = total_amount - principal

    # Fetch partner banks
    banks = list(BankPartner.objects.all()[:3])
    bank_lines = []
    for b in banks:
        bank_lines.append(f"• **{b.bank_name}**: {b.interest_rate_min}% - {b.interest_rate_max}% (Proc. Fee: {b.processing_fee_text})")

    reply = (
        f"💰 **Home Loan EMI Estimate**\n\n"
        f"• **Loan Amount**: ₹{principal:,.0f}\n"
        f"• **Interest Rate**: {annual_rate:.2f}%\n"
        f"• **Tenure**: {tenure_years} Years ({num_months} months)\n\n"
        f"📌 **Monthly EMI**: **₹{round(monthly_emi):,}/month**\n"
        f"• **Total Interest Payable**: ₹{round(total_interest):,}\n"
        f"• **Total Payment (Principal + Interest)**: ₹{round(total_amount):,}\n"
    )

    if bank_lines:
        reply += f"\n🏦 **Top Bank Partner Offers on CityNest**:\n" + "\n".join(bank_lines)

    quick_replies = [
        {"label": "Apply for Home Loan", "action": "apply_loan", "payload": {"amount": principal}},
        {"label": "Search Properties in Budget", "action": "search_properties", "payload": {"max_price": principal}},
        {"label": "Check Locality Rates", "action": "check_trends", "payload": {}},
    ]

    return {
        "reply": reply,
        "calculation": {
            "principal": principal,
            "annual_rate": annual_rate,
            "tenure_years": tenure_years,
            "monthly_emi": round(monthly_emi),
            "total_interest": round(total_interest),
            "total_amount": round(total_amount),
        },
        "quick_replies": quick_replies,
    }
