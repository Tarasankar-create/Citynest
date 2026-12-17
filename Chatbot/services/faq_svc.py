from Subscriptions.models import SubscriptionPlan


FAQ_DATABASE = [
    {
        "keywords": [
            "post", "list property", "how to list", "how do i list", "list my property",
            "add property", "post property", "sell property", "rent out", "post ad", "create listing"
        ],
        "question": "How do I list my property on CityNest?",
        "answer": (
            "Listing a property on CityNest is easy:\n"
            "1. **Log In / Sign Up** as a Property Owner or Builder.\n"
            "2. Click **'Post Property'** in your dashboard.\n"
            "3. Fill in basic details (BHK, location, price, description) and upload photos.\n"
            "4. Choose your preferred plan (Free or Featured Boost) and submit.\n"
            "5. Our moderation team verifies the listing within **2 to 4 business hours** before making it live."
        ),
        "quick_replies": [
            {"label": "Post Property Now", "action": "navigate", "payload": {"url": "/post-property"}},
            {"label": "View Subscription Plans", "action": "view_plans", "payload": {}},
            {"label": "Check Verification Benefits", "action": "faq", "payload": {"topic": "verification"}},
        ]
    },
    {
        "keywords": ["plan", "pricing", "subscription", "cost", "fee", "how much", "membership"],
        "question": "What are the subscription plans & pricing?",
        "answer": (
            "CityNest offers transparent plans tailored for Owners, Builders, and Service Providers:\n\n"
            "• **Basic / Free Plan**: Allows posting property ads with standard visibility.\n"
            "• **Verified Tag**: Adds a blue trust badge after document & physical inspection.\n"
            "• **Show on Top Boost**: Ranks your property at the top of search results and homepage for higher views.\n"
            "• **Builder Enterprise Plans**: High-volume unit listings with dedicated lead management."
        ),
        "quick_replies": [
            {"label": "View All Plans", "action": "view_plans", "payload": {}},
            {"label": "Post Property", "action": "navigate", "payload": {"url": "/post-property"}},
            {"label": "Contact Sales", "action": "contact_support", "payload": {}},
        ]
    },
    {
        "keywords": ["verify", "verification", "verified badge", "trust tag", "physical inspection"],
        "question": "What is the Verified Tag and how does it work?",
        "answer": (
            "A **Verified Tag** gives buyers 100% confidence:\n\n"
            "• Our field agent physically visits the site to verify boundaries and amenities.\n"
            "• We check ownership titles and RERA registration.\n"
            "• Verified properties receive **3x more buyer inquiries** and preferential search ranking."
        ),
        "quick_replies": [
            {"label": "Search Verified Properties", "action": "search_properties", "payload": {"verified": True}},
            {"label": "Book Site Inspection", "action": "book_visit", "payload": {}},
            {"label": "How to Post Property", "action": "faq", "payload": {"topic": "post"}},
        ]
    },
    {
        "keywords": ["rera", "approval", "rera registered", "rera number", "legal"],
        "question": "What is RERA and how does CityNest protect buyers?",
        "answer": (
            "**RERA (Real Estate Regulatory Authority)** safeguards home buyers against fraud:\n\n"
            "• All builder projects on CityNest must provide a valid RERA registration number.\n"
            "• We verify the RERA certificate against official state portals before displaying the **'RERA Approved'** badge.\n"
            "• RERA ensures transparent carpet area, escrow fund protection, and timely handover."
        ),
        "quick_replies": [
            {"label": "Explore RERA Projects", "action": "search_projects", "payload": {"rera": True}},
            {"label": "Calculate Home Loan EMI", "action": "calc_emi", "payload": {}},
            {"label": "Market Price Trends", "action": "check_trends", "payload": {}},
        ]
    },
    {
        "keywords": ["document", "documents", "papers", "paperwork", "deed", "khata", "patta"],
        "question": "What documents are required to buy or sell property in Odisha?",
        "answer": (
            "Key documents required include:\n\n"
            "1. **Title Deed / Sale Deed**: Proof of ownership.\n"
            "2. **Record of Rights (Patta/ROR)**: Verified land record.\n"
            "3. **Encumbrance Certificate (EC)**: Proof that property is free from legal dues.\n"
            "4. **BDA/CDA Approved Building Plan**: Municipal building clearance.\n"
            "5. **Property Tax Receipts & NOCs**: Up-to-date municipal tax payments."
        ),
        "quick_replies": [
            {"label": "Talk to Legal / Verification Agent", "action": "contact_support", "payload": {}},
            {"label": "Search Properties", "action": "search_properties", "payload": {}},
            {"label": "Apply for Home Loan", "action": "apply_loan", "payload": {}},
        ]
    },
    {
        "keywords": ["support", "contact", "helpline", "call", "agent", "phone", "email", "office"],
        "question": "How can I contact CityNest support?",
        "answer": (
            "We are here to help you 7 days a week!\n\n"
            "• 📞 **Helpline**: +91-674-2500123 / +91-9876543210\n"
            "• ✉️ **Email**: support@citynest.in\n"
            "• 🏢 **Office**: Saheed Nagar, Bhubaneswar, Odisha\n"
            "• ⏰ **Operating Hours**: Mon - Sat: 9:00 AM - 7:00 PM"
        ),
        "quick_replies": [
            {"label": "Request Callback", "action": "request_callback", "payload": {}},
            {"label": "Search Properties", "action": "search_properties", "payload": {}},
            {"label": "View Price Trends", "action": "check_trends", "payload": {}},
        ]
    }
]


def match_faq(query_text):
    """
    Matches user query to curated FAQ database.
    Returns matched item dict or None.
    """
    lowered = query_text.lower()
    best_match = None
    max_score = 0

    for item in FAQ_DATABASE:
        score = sum(1 for kw in item["keywords"] if kw in lowered)
        if score > max_score:
            max_score = score
            best_match = item

    if best_match and max_score > 0:
        return {
            "reply": f"💡 **{best_match['question']}**\n\n{best_match['answer']}",
            "quick_replies": best_match.get("quick_replies", []),
        }

    return None
