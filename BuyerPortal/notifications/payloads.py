def build_buyer_requirement_posted_payload(requirement) -> dict:
    return {
        "notification_type": "buyer_requirement_posted",
        "requirement_id": requirement.id,
        "title": requirement.title,
        "city": requirement.city,
        "property_type": requirement.property_type,
        "action_url": "/buyer/dashboard",
        "message": (
            f"Your requirement '{requirement.title}' in {requirement.city} has been posted. "
            f"Matching property alerts will be delivered directly to your inbox."
        ),
    }


def build_buyer_requirement_admin_payload(requirement) -> dict:
    min_b = f"₹{requirement.min_budget:,.0f}" if requirement.min_budget else "Any"
    max_b = f"₹{requirement.max_budget:,.0f}" if requirement.max_budget else "Any"
    return {
        "notification_type": "buyer_requirement_admin",
        "requirement_id": requirement.id,
        "buyer_id": requirement.buyer.user_id,
        "buyer_name": requirement.buyer.name,
        "buyer_mobile": requirement.buyer.mobile_number,
        "title": requirement.title,
        "city": requirement.city,
        "budget_range": f"{min_b} - {max_b}",
        "action_url": "/admin/enquiries/",
        "message": (
            f"New Buyer Requirement: '{requirement.title}' in {requirement.city} "
            f"(Budget: {min_b} - {max_b}) posted by {requirement.buyer.name} ({requirement.buyer.mobile_number})."
        ),
    }


def build_saved_search_match_payload(saved_search, listing) -> dict:
    loc = getattr(listing, "locality", "") or getattr(listing, "city", "")
    return {
        "notification_type": "buyer_search_match",
        "search_id": saved_search.id,
        "search_name": saved_search.name,
        "listing_id": listing.listing_id,
        "listing_title": listing.listing_title,
        "action_url": f"/properties/{listing.listing_id}",
        "message": (
            f"New match for your saved search '{saved_search.name}': "
            f"'{listing.listing_title}' in {loc}!"
        ),
    }


def build_buyer_welcome_payload(user) -> dict:
    return {
        "notification_type": "buyer_welcome",
        "user_id": user.user_id,
        "name": user.name,
        "action_url": "/buyer/dashboard",
        "message": (
            f"Welcome to CityNest, {user.name}! Set up your search preferences "
            f"in your dashboard to receive personalized property recommendations."
        ),
    }


def build_buyer_low_credit_payload(credit) -> dict:
    rem = credit.credits_remaining
    return {
        "notification_type": "buyer_credit_low",
        "credits_remaining": rem,
        "action_url": "/buyer/dashboard",
        "message": (
            f"Low Contact Credits: You have {rem} contact reveal{'s' if rem != 1 else ''} remaining. "
            f"Upgrade to Buyer Standard or Premium for unlimited owner contacts."
        ),
    }
