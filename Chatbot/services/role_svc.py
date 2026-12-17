from django.db.models import Q
from Listings.models import PropertyListing
from Builder.models import BuilderProject, BuilderLead
from Inspection.models import InspectionSlot
from ServiceProvider.models import ServiceProviderProfile, ServiceBooking
from Subscriptions.models import SubscriptionPlan


def detect_user_role(user=None, context=None, query_params=None):
    """
    Identifies the active user role among:
    BUYER, OWNER, BUILDER, BUILDER_AGENT, SERVICE_PROVIDER, ADMIN.
    """
    context = context or {}
    query_params = query_params or {}

    # 1. From authenticated user
    if user and getattr(user, "is_authenticated", False):
        role = getattr(user, "role", None)
        if role:
            # Map CITY_NEST_AGENT to BUILDER_AGENT handling
            if role == "CITY_NEST_AGENT":
                return "BUILDER_AGENT"
            return role

    # 2. From request query_params or context
    explicit_role = query_params.get("role") or context.get("role") or context.get("user_role")
    if explicit_role:
        clean = explicit_role.upper().strip()
        if clean in ["OWNER", "BUILDER", "BUILDER_AGENT", "AGENT", "SERVICE_PROVIDER", "BUYER", "ADMIN"]:
            return "BUILDER_AGENT" if clean == "AGENT" else clean

    return "BUYER"


def get_role_configuration(role, user=None):
    """
    Returns role-tailored greeting, category menu, and quick reply chips.
    """
    name = (getattr(user, "name", None) or "Partner") if (user and user.is_authenticated) else ""
    name_str = f", {name}" if name else ""

    if role == "OWNER":
        greeting = (
            f"Hello{name_str}! 🔑 Welcome to the **CityNest Owner Assistant**.\n\n"
            "How can I assist you with your property today?\n"
            "• 📋 **Check My Listing Status** (Approved / Pending / Requires Payment)\n"
            "• 📬 **View Buyer Enquiries** received on your listings\n"
            "• ➕ **Guide to Post a New Property** (photos, documents & plans)\n"
            "• ⚡ **Boost My Listing** with *Show on Top* or *Verified Tag*\n"
            "• 💳 **Owner Subscription Plans & Benefits**\n"
            "• 📊 **Locality Price Trends** (check fair rent/sale rates in your area)"
        )
        categories = [
            {"id": "owner_listings", "title": "My Listings & Status", "icon": "home", "action": "owner_listings", "description": "Check approval & publication status of your ads"},
            {"id": "owner_leads", "title": "Buyer Enquiries", "icon": "mail", "action": "owner_leads", "description": "Messages & callbacks requested by interested buyers"},
            {"id": "owner_post", "title": "Post New Property", "icon": "plus-circle", "action": "owner_post", "description": "Step-by-step guidance to publish rent/sale ads"},
            {"id": "owner_boost", "title": "Verified Tag & Boost", "icon": "shield-check", "action": "owner_boost", "description": "Physical inspection badge & top search promotion"},
            {"id": "owner_plans", "title": "Owner Plans & Pricing", "icon": "credit-card", "action": "owner_plans", "description": "Free vs Premium ad posting plans"},
            {"id": "price_trends", "title": "Locality Price Rates", "icon": "trending-up", "action": "check_trends", "description": "Compare price per sq.ft across Bhubaneswar"},
        ]
        quick_replies = [
            {"label": "📋 My Listing Status", "action": "owner_listings", "payload": {}},
            {"label": "📬 Buyer Enquiries", "action": "owner_leads", "payload": {}},
            {"label": "➕ How to Post Property", "action": "owner_post", "payload": {}},
            {"label": "⚡ Verified & Boost Benefits", "action": "owner_boost", "payload": {}},
            {"label": "💳 Owner Plans", "action": "owner_plans", "payload": {}},
        ]

    elif role == "BUILDER":
        greeting = (
            f"Hello{name_str}! 🏗️ Welcome to the **CityNest Developer & Builder Assistant**.\n\n"
            "I'm here to help manage your projects, inventory, and buyer leads:\n"
            "• 🏗️ **Check My Projects** (moderation status & live units)\n"
            "• 📈 **View Project Leads** (direct buyer inquiries & visit requests)\n"
            "• 🛡️ **RERA Verification Guide** (how to get the 'RERA Approved' badge)\n"
            "• ➕ **Add New Project / Towers** (unit configurations & brochures)\n"
            "• 💼 **Co-Broking Network** (collaborate with CityNest independent agents)\n"
            "• 💳 **Builder Enterprise Plans**"
        )
        categories = [
            {"id": "builder_projects", "title": "My Projects & Status", "icon": "layers", "action": "builder_projects", "description": "Track approval & live status of your residential/commercial projects"},
            {"id": "builder_leads", "title": "Project Leads & Visits", "icon": "users", "action": "builder_leads", "description": "View buyer inquiries generated for your projects"},
            {"id": "builder_rera", "title": "RERA Approval Guide", "icon": "award", "action": "builder_rera", "description": "Get RERA Approved trust badge on your project cards"},
            {"id": "builder_add_project", "title": "Add Project & Units", "icon": "plus-square", "action": "builder_add_project", "description": "Setup project towers, floor plans and pricing"},
            {"id": "builder_cobroking", "title": "Co-Broking Network", "icon": "briefcase", "action": "builder_cobroking", "description": "Offer commission splits to independent agents"},
            {"id": "builder_plans", "title": "Builder Plans", "icon": "credit-card", "action": "builder_plans", "description": "Enterprise developer listing subscriptions"},
        ]
        quick_replies = [
            {"label": "🏗️ My Projects Status", "action": "builder_projects", "payload": {}},
            {"label": "📈 Project Leads", "action": "builder_leads", "payload": {}},
            {"label": "🛡️ RERA Approval Guide", "action": "builder_rera", "payload": {}},
            {"label": "➕ Add New Project", "action": "builder_add_project", "payload": {}},
            {"label": "🤝 Co-Broking Guide", "action": "builder_cobroking", "payload": {}},
        ]

    elif role == "BUILDER_AGENT":
        greeting = (
            f"Hello{name_str}! 👔 Welcome to the **CityNest Partner Agent Assistant**.\n\n"
            "Here to assist with your field inspections, client visits, and payouts:\n"
            "• 📅 **Today's Assigned Inspections** (view buyer visits & timings)\n"
            "• 📍 **Physical Inspection & Check-in Guide** (GPS check-in & reports)\n"
            "• 💵 **Commission & Co-Broking Payouts**\n"
            "• 🤝 **Available Co-Broking Projects** (developer inventory to sell)\n"
            "• 🔍 **Quick Property Search** (find options to recommend to your buyers)"
        )
        categories = [
            {"id": "agent_visits", "title": "Assigned Site Visits", "icon": "calendar", "action": "agent_visits", "description": "View buyer inspection slots assigned to you"},
            {"id": "agent_checkin", "title": "Inspection Check-in Guide", "icon": "map-pin", "action": "agent_checkin", "description": "How to verify properties and complete field visits"},
            {"id": "agent_commission", "title": "Commissions & Payouts", "icon": "dollar-sign", "action": "agent_commission", "description": "Understand commission split and payout schedule"},
            {"id": "agent_cobrok", "title": "Co-Broking Projects", "icon": "briefcase", "action": "agent_cobrok", "description": "Developer projects open for agent co-broking"},
            {"id": "property_search", "title": "Search Properties for Clients", "icon": "search", "action": "search_properties", "description": "Find apartments & commercial units for buyers"},
        ]
        quick_replies = [
            {"label": "📅 My Assigned Visits", "action": "agent_visits", "payload": {}},
            {"label": "📍 Field Check-in Steps", "action": "agent_checkin", "payload": {}},
            {"label": "💵 Commission Structure", "action": "agent_commission", "payload": {}},
            {"label": "🤝 Co-Broking Projects", "action": "agent_cobrok", "payload": {}},
            {"label": "🔍 Search Properties", "action": "search_properties", "payload": {}},
        ]

    elif role == "SERVICE_PROVIDER":
        greeting = (
            f"Hello{name_str}! 🛠️ Welcome to the **CityNest Service Partner Assistant**.\n\n"
            "Here to help you grow your business and manage client bookings:\n"
            "• 📦 **Check Client Bookings & Quotes** (electrical, painting, venues)\n"
            "• 🏛️ **Venue & Mandap Setup Guide** (shifting times, lawns & guest capacity)\n"
            "• ⭐ **Get 'Verified Provider' Badge** (3x more customer inquiries)\n"
            "• 🛠️ **Update Services & Hourly/Project Pricing**\n"
            "• 💳 **Service Provider Subscription Plans**"
        )
        categories = [
            {"id": "sp_bookings", "title": "Client Bookings & Quotes", "icon": "inbox", "action": "sp_bookings", "description": "Manage incoming quote requests and scheduled jobs"},
            {"id": "sp_venue", "title": "Venue / Mandap Setup", "icon": "home", "action": "sp_venue", "description": "Configure Banquet halls, Mandaps, shifting hours and capacity"},
            {"id": "sp_verified", "title": "Verified Provider Tag", "icon": "check-circle", "action": "sp_verified", "description": "Boost credibility with official CityNest verification"},
            {"id": "sp_services", "title": "Manage Services & Pricing", "icon": "tool", "action": "sp_services", "description": "Update hourly rates and service portfolio"},
            {"id": "sp_plans", "title": "Service Provider Plans", "icon": "credit-card", "action": "sp_plans", "description": "Subscription plans for professionals & venue owners"},
        ]
        quick_replies = [
            {"label": "📦 Client Bookings", "action": "sp_bookings", "payload": {}},
            {"label": "🏛️ Venue & Mandap Guide", "action": "sp_venue", "payload": {}},
            {"label": "⭐ Verified Provider Badge", "action": "sp_verified", "payload": {}},
            {"label": "🛠️ Update Service Pricing", "action": "sp_services", "payload": {}},
            {"label": "💳 Partner Plans", "action": "sp_plans", "payload": {}},
        ]

    else:
        # Default BUYER / Visitor
        from .router import DEFAULT_GREETING, DEFAULT_QUICK_REPLIES
        greeting = DEFAULT_GREETING
        quick_replies = DEFAULT_QUICK_REPLIES
        categories = [
            {"id": "property_search", "title": "Search Properties", "icon": "building", "description": "Find verified apartments, villas, and commercial spaces", "action": "search_properties"},
            {"id": "site_visit", "title": "Book Site Visit", "icon": "calendar", "description": "Schedule a site inspection with a CityNest agent", "action": "book_visit"},
            {"id": "price_trends", "title": "Rates & Trends", "icon": "trending-up", "description": "Locality property rates and market growth in Bhubaneswar", "action": "check_trends"},
            {"id": "services", "title": "Home Services & Venues", "icon": "tool", "description": "Book electricians, painters, decorators, and Mandaps", "action": "search_services"},
            {"id": "loan_calculator", "title": "Home Loan EMI", "icon": "calculator", "description": "Instant EMI calculator and bank interest rates", "action": "calc_emi"},
            {"id": "faq", "title": "FAQs & Support", "icon": "help-circle", "description": "How to post ads, subscription plans, and RERA rules", "action": "faq"},
        ]

    return {
        "greeting": greeting,
        "categories": categories,
        "quick_replies": quick_replies,
    }


def handle_role_specific_query(text, user=None, role=None, action=None, action_payload=None):
    """
    Handles specialized dashboard queries and intent actions for specific user roles.
    Returns dict {handled: True, reply: ..., data: ..., quick_replies: ...} or {handled: False}
    """
    lowered = text.lower() if text else ""
    action = action or ""

    # ==========================================
    # 1. OWNER ACTIONS & QUERIES
    # ==========================================
    if role == "OWNER" or action.startswith("owner_"):
        # Check My Listing Status
        if action == "owner_listings" or any(k in lowered for k in ["my listing", "property status", "approval status", "my properties"]):
            if user and getattr(user, "is_authenticated", False):
                user_id = getattr(user, "user_id", "")
                listings = list(PropertyListing.objects.filter(user=user_id)[:5])
                if listings:
                    lines = ["📋 **Your Property Listings Status**:\n"]
                    for p in listings:
                        status_badge = (
                            "✅ Approved & Live" if (p.moderation_status == "approved" and p.is_active)
                            else ("⏳ Pending Approval" if p.moderation_status == "pending"
                            else f"⚠️ {p.get_moderation_status_display() if hasattr(p, 'get_moderation_status_display') else p.moderation_status}")
                        )
                        b_badge = ""
                        if getattr(p, "builder_project", None):
                            b_status = getattr(p, "builder_approval_status", "pending")
                            b_badge = f" | Project: {p.builder_project.project_name} ({b_status.upper()})"
                        lines.append(f"• **{p.listing_title}** ({p.listing_id})")
                        lines.append(f"  Status: {status_badge}{b_badge} | Price: ₹{p.property_price:,.0f}")
                        lines.append(f"  [View / Edit Listing](/owner/listings/{p.listing_id})\n")

                    reply = "\n".join(lines).strip()
                    quick_replies = [
                        {"label": "📬 Buyer Enquiries", "action": "owner_leads", "payload": {}},
                        {"label": "➕ Post Another Property", "action": "owner_post", "payload": {}},
                        {"label": "⚡ Boost Property", "action": "owner_boost", "payload": {}},
                    ]
                    return {"handled": True, "reply": reply, "data": {"listings_count": len(listings)}, "quick_replies": quick_replies}
                else:
                    return {
                        "handled": True,
                        "reply": "You haven't posted any properties yet! You can publish your first ad in less than 3 minutes.",
                        "data": {},
                        "quick_replies": [
                            {"label": "➕ Post Property Now", "action": "owner_post", "payload": {}},
                            {"label": "💳 View Owner Plans", "action": "owner_plans", "payload": {}},
                        ]
                    }
            else:
                return {
                    "handled": True,
                    "reply": (
                        "🔑 **How to Check Your Listing Status**:\n\n"
                        "1. **Log in** to your CityNest Owner account.\n"
                        "2. Go to **Dashboard &rarr; My Listings**.\n"
                        "3. You will see live badges: **Approved**, **Pending Approval**, or **Needs Revision**.\n"
                        "4. Once approved by our moderation team, your ad goes live instantly across CityNest!"
                    ),
                    "data": {},
                    "quick_replies": [
                        {"label": "➕ How to Post Property", "action": "owner_post", "payload": {}},
                        {"label": "⚡ Verified Tag Benefits", "action": "owner_boost", "payload": {}},
                    ]
                }

        # Check My Buyer Enquiries
        if action == "owner_leads" or any(k in lowered for k in ["enquir", "leads", "buyer message", "who called"]):
            if user and getattr(user, "is_authenticated", False):
                user_id = getattr(user, "user_id", "")
                owner_listing_ids = list(PropertyListing.objects.filter(user=user_id).values_list("listing_id", flat=True))
                from Enquiry.models import Enquiry
                enquiries = list(Enquiry.objects.filter(listing_id__in=owner_listing_ids).order_by("-created_at")[:5])
                if enquiries:
                    lines = [f"📬 **Recent Buyer Inquiries ({len(enquiries)})**:\n"]
                    for e in enquiries:
                        lines.append(f"• **{e.name}** ({e.mobile}) - Listing: {e.listing_id or 'General'}")
                        lines.append(f"  Type: {e.get_enquiry_type_display() if hasattr(e, 'get_enquiry_type_display') else e.enquiry_type} | Message: \"{e.message[:50]}...\"\n")
                    reply = "\n".join(lines).strip()
                    return {
                        "handled": True,
                        "reply": reply,
                        "data": {"enquiries_count": len(enquiries)},
                        "quick_replies": [
                            {"label": "📋 My Listings", "action": "owner_listings", "payload": {}},
                            {"label": "⚡ Boost Property", "action": "owner_boost", "payload": {}},
                        ]
                    }
                else:
                    return {
                        "handled": True,
                        "reply": "No buyer inquiries received yet for your properties. Consider boosting your property with **Show on Top** for 5x more views!",
                        "data": {},
                        "quick_replies": [
                            {"label": "⚡ Boost My Property", "action": "owner_boost", "payload": {}},
                            {"label": "📋 My Listings", "action": "owner_listings", "payload": {}},
                        ]
                    }

        # Owner Post Property Guide
        if action == "owner_post" or any(k in lowered for k in ["how to post", "post ad", "post property", "add property", "post", "listing guide", "how do i post"]):
            reply = (
                "➕ **Step-by-Step Guide to Post Property on CityNest**:\n\n"
                "1. **Log in** & click **'Post Property'** in your Owner Dashboard.\n"
                "2. **Basic Details**: Select Sale or Rent, BHK (1-5 BHK / Villa / Commercial), and carpet area.\n"
                "3. **Location**: Enter locality (e.g. Patia, Nayapalli), street address, and landmark.\n"
                "4. **Price & Amenities**: Set your expected price/rent, maintenance charges, and amenities.\n"
                "5. **Photos & Documents**: Upload at least 3 high-resolution photos and title deed or electricity bill.\n"
                "6. **Submit**: Moderation approves verified ads within **2 to 4 hours**."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {"url": "/owner/post-property"},
                "quick_replies": [
                    {"label": "⚡ Verified Tag & Boost", "action": "owner_boost", "payload": {}},
                    {"label": "💳 Owner Plans", "action": "owner_plans", "payload": {}},
                    {"label": "📊 Locality Rates", "action": "check_trends", "payload": {}},
                ]
            }

        # Owner Boost & Verified Tag
        if action == "owner_boost" or any(k in lowered for k in ["boost", "verified tag", "show on top", "verified badge"]):
            reply = (
                "⚡ **CityNest Verified Tag & Show on Top Boost**:\n\n"
                "• **Blue Verified Tag**:\n"
                "  - Our field executive physically inspects the property and verifies documents.\n"
                "  - Gives buyers 100% trust and generates **3x more calls**.\n"
                "• **Show on Top Boost**:\n"
                "  - Pins your listing to the **#1 spot** in search results and homepage carousel.\n"
                "  - Receive up to **5x higher views** and faster deal closure."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "📋 My Listing Status", "action": "owner_listings", "payload": {}},
                    {"label": "➕ Post Property", "action": "owner_post", "payload": {}},
                ]
            }

        # Owner Plans
        if action == "owner_plans" or any(k in lowered for k in ["owner plan", "owner subscription", "ad pricing"]):
            plans = list(SubscriptionPlan.objects.filter(role_type="OWNER", is_active=True)[:3])
            plan_lines = []
            for pl in plans:
                plan_lines.append(f"• **{pl.name}**: ₹{pl.price:,.0f} ({pl.billing_cycle}) - {pl.listing_limit} Listing(s)")
            plan_str = "\n".join(plan_lines) if plan_lines else (
                "• **Free Basic Plan**: 1 standard listing\n"
                "• **Silver Plan**: ₹999 - 3 listings with Verified Tag\n"
                "• **Gold Plan**: ₹1,999 - 5 listings + 30-Day Show on Top Boost"
            )
            reply = f"💳 **CityNest Owner Plans & Pricing**:\n\n{plan_str}\n\nChoose the plan that suits your portfolio best in your dashboard."
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "➕ Post Property", "action": "owner_post", "payload": {}},
                    {"label": "📋 My Listings", "action": "owner_listings", "payload": {}},
                ]
            }

    # ==========================================
    # 2. BUILDER ACTIONS & QUERIES
    # ==========================================
    if role == "BUILDER" or action.startswith("builder_"):
        # Builder RERA Guide (checked before general projects to prioritize RERA questions)
        if action == "builder_rera" or any(k in lowered for k in ["rera", "rera approve", "rera badge", "rera certificate"]):
            reply = (
                "🛡️ **How to Get the 'RERA Approved' Badge on CityNest**:\n\n"
                "1. **RERA Registration Number**: Enter your state RERA ID (e.g. `RP/19/2026/00123`).\n"
                "2. **Certificate Upload**: Attach the official RERA project certificate PDF or scan.\n"
                "3. **Verification**: CityNest compliance team validates the ID with the Odisha RERA registry within 24 hours.\n"
                "4. **RERA Badge**: Once verified, your project receives the green **'RERA Approved'** badge on search cards and project banners."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "🏗️ My Projects", "action": "builder_projects", "payload": {}},
                    {"label": "➕ Add Project", "action": "builder_add_project", "payload": {}},
                ]
            }

        # Check Builder Projects
        if action == "builder_projects" or any(k in lowered for k in ["my project", "project status", "builder project"]):
            if user and getattr(user, "is_authenticated", False):
                projects = list(BuilderProject.objects.filter(builder=user)[:5])
                if projects:
                    lines = ["🏗️ **Your Builder Projects**:\n"]
                    for prj in projects:
                        rera_str = "🛡️ RERA Approved" if prj.rera_approved else "Pending RERA"
                        lines.append(f"• **{prj.project_name}** ({prj.project_id})")
                        lines.append(f"  Type: {prj.project_type} | Status: {prj.moderation_status.upper()} | {rera_str}")
                        lines.append(f"  Price: From ₹{prj.min_price:,.0f} | Units: {prj.available_units}/{prj.total_units} available\n")
                    reply = "\n".join(lines).strip()
                    return {
                        "handled": True,
                        "reply": reply,
                        "data": {"projects_count": len(projects)},
                        "quick_replies": [
                            {"label": "📈 Project Leads", "action": "builder_leads", "payload": {}},
                            {"label": "🛡️ RERA Approval Guide", "action": "builder_rera", "payload": {}},
                            {"label": "➕ Add Project", "action": "builder_add_project", "payload": {}},
                        ]
                    }
                else:
                    return {
                        "handled": True,
                        "reply": "You haven't listed any builder projects yet. You can launch your township, apartment complex, or plotted scheme on CityNest today!",
                        "data": {},
                        "quick_replies": [
                            {"label": "➕ Add Project", "action": "builder_add_project", "payload": {}},
                            {"label": "🛡️ RERA Approval Guide", "action": "builder_rera", "payload": {}},
                        ]
                    }
            else:
                return {
                    "handled": True,
                    "reply": (
                        "🏗️ **Developer Project Portal on CityNest**:\n\n"
                        "Log in to your Builder Dashboard to:\n"
                        "• Showcase multi-tower projects with master plans & 3D walkthroughs\n"
                        "• Manage unit inventory (2 BHK, 3 BHK, Penthouse, Commercial)\n"
                        "• Track live buyer leads and automated site inspection requests."
                    ),
                    "data": {},
                    "quick_replies": [
                        {"label": "🛡️ RERA Verification Guide", "action": "builder_rera", "payload": {}},
                        {"label": "➕ Add Project", "action": "builder_add_project", "payload": {}},
                    ]
                }

        # Co-Broking Guide
        if action == "builder_cobroking" or any(k in lowered for k in ["co-brok", "cobroking", "agent split"]):
            reply = (
                "🤝 **CityNest Co-Broking Network for Developers**:\n\n"
                "• Connect with 200+ verified independent real estate agents across Odisha.\n"
                "• Set your commission split percentage (e.g. 2.0% - 3.5%).\n"
                "• Partner agents bring pre-qualified buyers and conduct site visits on your behalf.\n"
                "• CityNest escrow ensures seamless deal tracking and payout reconciliation."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "🏗️ My Projects", "action": "builder_projects", "payload": {}},
                    {"label": "📈 Project Leads", "action": "builder_leads", "payload": {}},
                ]
            }

    # ==========================================
    # 3. BUILDER AGENT / INDEPENDENT AGENT
    # ==========================================
    if role == "BUILDER_AGENT" or action.startswith("agent_"):
        # Agent Assigned Site Visits
        if action == "agent_visits" or any(k in lowered for k in ["assigned visit", "my visits", "inspection slot", "today visit"]):
            if user and getattr(user, "is_authenticated", False):
                slots = list(InspectionSlot.objects.filter(agent=user).order_by("scheduled_datetime")[:5])
                if slots:
                    lines = ["📅 **Your Assigned Site Inspections**:\n"]
                    for s in slots:
                        lines.append(f"• **Listing {s.listing_id}** — {s.scheduled_datetime.strftime('%d %b %Y, %I:%M %p')}")
                        lines.append(f"  Buyer: {s.buyer_name} ({s.buyer_mobile}) | Status: {s.status.upper()}\n")
                    reply = "\n".join(lines).strip()
                    return {
                        "handled": True,
                        "reply": reply,
                        "data": {"slots_count": len(slots)},
                        "quick_replies": [
                            {"label": "📍 Field Check-in Steps", "action": "agent_checkin", "payload": {}},
                            {"label": "💵 Commission Structure", "action": "agent_commission", "payload": {}},
                        ]
                    }
                else:
                    return {
                        "handled": True,
                        "reply": "No site visit inspections currently assigned to your queue. You will receive an SMS and dashboard notification when a buyer schedules a visit.",
                        "data": {},
                        "quick_replies": [
                            {"label": "📍 Field Check-in Steps", "action": "agent_checkin", "payload": {}},
                            {"label": "🤝 Co-Broking Projects", "action": "agent_cobrok", "payload": {}},
                        ]
                    }
            else:
                return {
                    "handled": True,
                    "reply": (
                        "👔 **CityNest Partner Agent Dashboard**:\n\n"
                        "Log in as an Agent to view:\n"
                        "• Scheduled buyer site visits with exact property GPS coordinates\n"
                        "• Buyer contact numbers and visit time slots\n"
                        "• Inspection check-in and digital sign-off reports."
                    ),
                    "data": {},
                    "quick_replies": [
                        {"label": "📍 Field Check-in Steps", "action": "agent_checkin", "payload": {}},
                        {"label": "💵 Commission Structure", "action": "agent_commission", "payload": {}},
                    ]
                }

        # Agent Check-in Guide
        if action == "agent_checkin" or any(k in lowered for k in ["check-in", "checkin", "how to inspect", "conduct visit"]):
            reply = (
                "📍 **Agent Inspection & Check-in Protocol**:\n\n"
                "1. **Arrival**: Arrive 10 minutes before the scheduled time.\n"
                "2. **Check-In**: Click **'Start Inspection'** in the Agent Portal to log your GPS arrival.\n"
                "3. **Buyer Verification**: Welcome the buyer and guide them through the property specifications.\n"
                "4. **Field Report**: Take 2 site inspection photos (boundaries & interior) and enter buyer feedback.\n"
                "5. **Complete**: Mark the inspection slot as **Completed** to register credit."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "📅 Assigned Visits", "action": "agent_visits", "payload": {}},
                    {"label": "💵 Commission Payouts", "action": "agent_commission", "payload": {}},
                ]
            }

        # Agent Commission Structure
        if action == "agent_commission" or any(k in lowered for k in ["commission", "payout", "agent fee", "how much agent"]):
            reply = (
                "💵 **CityNest Agent Commission & Earnings**:\n\n"
                "• **Site Inspection Fee**: Paid for verified physical property visits and buyer accompany.\n"
                "• **Co-Broking Deal Closures**: Earn **50% to 70%** of total broker commission upon registration.\n"
                "• **Payout Cycle**: Verified commissions are credited directly to your registered bank account weekly on Tuesdays."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "📅 Assigned Visits", "action": "agent_visits", "payload": {}},
                    {"label": "🤝 Co-Broking Projects", "action": "agent_cobrok", "payload": {}},
                ]
            }

        # Agent KYC & Verification Status
        if action == "agent_verification" or any(k in lowered for k in ["agent kyc", "verification status", "am i verified", "digio"]):
            v_status = getattr(user, "verification_status", "UNVERIFIED") if (user and user.is_authenticated) else "UNVERIFIED"
            v_label = "✅ Verified Partner Agent" if v_status == "VERIFIED" else ("⏳ Verification Pending" if v_status == "PENDING" else "⚠️ Unverified")
            rera_ok = user.is_rera_verified() if (user and hasattr(user, "is_rera_verified")) else False
            reply = (
                f"🛡️ **Agent Verification Status**: {v_label}\n\n"
                f"• **RERA Verified**: {'Yes' if rera_ok else 'Pending Document'}\n"
                f"• **Mobile Verified**: {'Yes' if getattr(user, 'is_mobile_verified', False) else 'Pending'}\n"
                f"• **Email Verified**: {'Yes' if getattr(user, 'is_email_verified', False) else 'Pending'}\n\n"
                "Complete your Digio KYC & RERA certificate upload to access premium co-broking deals."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {"verification_status": v_status},
                "quick_replies": [
                    {"label": "🤝 Co-Broking Projects", "action": "agent_cobrok", "payload": {}},
                    {"label": "📅 Assigned Visits", "action": "agent_visits", "payload": {}},
                ]
            }

        # Agent Co-Broking Projects
        if action == "agent_cobrok" or any(k in lowered for k in ["co-brok project", "builder projects to sell", "channel partner"]):
            prj_qs = BuilderProject.objects.filter(is_active=True, moderation_status="approved")
            if hasattr(BuilderProject, "open_for_channel_partners"):
                prj_qs = prj_qs.filter(open_for_channel_partners=True)
            projects = list(prj_qs[:4])
            lines = ["🤝 **Top Builder Projects Open for Agent Co-Broking**:\n"]
            for prj in projects:
                lines.append(f"• **{prj.project_name}** ({prj.locality or prj.city}) — From ₹{prj.min_price:,.0f}")
                lines.append(f"  Developer: {prj.developer_name} | Units: {prj.available_units} left\n")
            if not projects:
                lines.append("Currently no developer projects are marked open for co-broking. Check back soon!")
            reply = "\n".join(lines).strip()
            return {
                "handled": True,
                "reply": reply,
                "data": {"projects_count": len(projects)},
                "quick_replies": [
                    {"label": "💵 Commission Structure", "action": "agent_commission", "payload": {}},
                    {"label": "📅 My Assigned Visits", "action": "agent_visits", "payload": {}},
                ]
            }

    # ==========================================
    # 4. SERVICE PROVIDER (PAINTERS, VENUES, MANDAPS)
    # ==========================================
    if role == "SERVICE_PROVIDER" or action.startswith("sp_"):
        # Service Provider Bookings
        if action == "sp_bookings" or any(k in lowered for k in ["my booking", "client request", "quote request"]):
            if user and getattr(user, "is_authenticated", False):
                bookings = list(ServiceBooking.objects.filter(provider__user=user).order_by("-created_at")[:5])
                if bookings:
                    lines = [f"📦 **Your Client Bookings ({len(bookings)})**:\n"]
                    for b in bookings:
                        lines.append(f"• **{b.customer_name}** ({b.customer_mobile}) — {b.service_type}")
                        lines.append(f"  Status: {b.status.upper()} | Date: {b.preferred_date or b.event_or_move_date}\n")
                    reply = "\n".join(lines).strip()
                    return {
                        "handled": True,
                        "reply": reply,
                        "data": {"bookings_count": len(bookings)},
                        "quick_replies": [
                            {"label": "🏛️ Venue & Mandap Guide", "action": "sp_venue", "payload": {}},
                            {"label": "⭐ Verified Badge", "action": "sp_verified", "payload": {}},
                        ]
                    }
                else:
                    return {
                        "handled": True,
                        "reply": "No new client bookings recorded yet. Enhance your profile description and services offered to attract more clients!",
                        "data": {},
                        "quick_replies": [
                            {"label": "⭐ Verified Provider Badge", "action": "sp_verified", "payload": {}},
                            {"label": "🛠️ Update Service Pricing", "action": "sp_services", "payload": {}},
                        ]
                    }
            else:
                return {
                    "handled": True,
                    "reply": (
                        "🛠️ **CityNest Service Provider Portal**:\n\n"
                        "Log in to your Service Provider account to:\n"
                        "• Receive instant quote requests from home owners & event planners\n"
                        "• Accept or reschedule service jobs and hall bookings\n"
                        "• Track client ratings and verified reviews."
                    ),
                    "data": {},
                    "quick_replies": [
                        {"label": "🏛️ Venue & Mandap Guide", "action": "sp_venue", "payload": {}},
                        {"label": "⭐ Verified Badge", "action": "sp_verified", "payload": {}},
                    ]
                }

        # Venue & Mandap Setup Guide
        if action == "sp_venue" or any(k in lowered for k in ["mandap", "banquet", "venue setup", "hall listing", "shifting time"]):
            reply = (
                "🏛️ **Venue & Mandap Listing Guide for Owners**:\n\n"
                "1. **Category**: Choose Mandap, Banquet Hall, Convention Hall, or Open Lawn.\n"
                "2. **Capacity & Spaces**: Specify floating capacity, seated guest count, and dining hall size.\n"
                "3. **Shifting Times**: Set check-in and check-out slots (e.g., Morning Shift: 8 AM - 4 PM; Evening Shift: 6 PM - 2 AM).\n"
                "4. **Amenities**: Tag AC, generator backup, catering kitchen, valet parking, and bridal suites.\n"
                "5. **Pricing**: Provide base hall rental or per-plate catering quotes."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "⭐ Verified Provider Badge", "action": "sp_verified", "payload": {}},
                    {"label": "📦 Client Bookings", "action": "sp_bookings", "payload": {}},
                ]
            }

        # Verified Service Provider Badge & KYC Status
        if action == "sp_verified" or any(k in lowered for k in ["verified provider", "provider badge", "sp verify", "provider kyc"]):
            profile = getattr(user, "service_provider_profile", None) if (user and user.is_authenticated) else None
            kyc = getattr(profile, "kyc_details", None) if profile else None
            if kyc:
                status_map = {
                    "approved": "✅ Verified & Approved",
                    "pending": "⏳ Under Admin Review",
                    "rejected": f"❌ Action Needed: {kyc.admin_remarks or 'Documents require revision'}",
                }
                status_str = status_map.get(kyc.kyc_status, kyc.kyc_status.title())
                pan_masked = f"{kyc.pan_number[:2]}****{kyc.pan_number[-2:]}" if len(kyc.pan_number) >= 4 else "Registered"
                reply = (
                    f"⭐ **Your Verification & KYC Status**: {status_str}\n\n"
                    f"• **Business Name**: {profile.business_name}\n"
                    f"• **PAN Registered**: {pan_masked}\n"
                    f"• **License/Cert**: {kyc.certificate_number or kyc.trade_license or 'Submitted'}\n"
                    f"• **Verified On**: {kyc.verified_at.strftime('%d %b %Y') if kyc.verified_at else 'In Review'}\n\n"
                    "You can review your documents in **Dashboard &rarr; Profile &rarr; Verification**."
                )
                return {
                    "handled": True,
                    "reply": reply,
                    "data": {"kyc_status": kyc.kyc_status},
                    "quick_replies": [
                        {"label": "📦 Client Bookings", "action": "sp_bookings", "payload": {}},
                        {"label": "🛠️ Update Service Pricing", "action": "sp_services", "payload": {}},
                    ]
                }
            elif profile:
                reply = (
                    "⭐ **Submit Your KYC for Verified Badge**:\n\n"
                    f"Hi {profile.business_name}! You have not completed Step 2 KYC verification yet.\n\n"
                    "• **Why Verify?** Verified profiles are shown at the top of the search directory and receive **3x more client calls**.\n"
                    "• **What is needed?** Trade License / PAN and Business Address Proof.\n\n"
                    "Upload your documents in **Dashboard &rarr; Profile &rarr; Verification**."
                )
                return {
                    "handled": True,
                    "reply": reply,
                    "data": {"kyc_status": "not_submitted"},
                    "quick_replies": [
                        {"label": "📦 Client Bookings", "action": "sp_bookings", "payload": {}},
                        {"label": "💳 Partner Plans", "action": "sp_plans", "payload": {}},
                    ]
                }

            reply = (
                "⭐ **How to Get the 'Verified Service Provider' Badge**:\n\n"
                "• **Benefits**: Verified profiles are highlighted at the top of the Services Directory and receive **3x more client calls**.\n"
                "• **Requirements**:\n"
                "  1. Valid Government ID (Aadhaar / PAN) or Trade License / GST.\n"
                "  2. Minimum 1 year of proven track record or 5+ completed projects.\n"
                "  3. Positive customer rating above 4.0 stars.\n"
                "• Submit verification documents in **Dashboard &rarr; Profile &rarr; Verification**."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "📦 Client Bookings", "action": "sp_bookings", "payload": {}},
                    {"label": "💳 Partner Plans", "action": "sp_plans", "payload": {}},
                ]
            }

        # Service Pricing & Portfolio
        if action == "sp_services" or any(k in lowered for k in ["update price", "service rate", "hourly rate"]):
            reply = (
                "🛠️ **Updating Your Services & Pricing**:\n\n"
                "• Go to **Provider Dashboard &rarr; Services & Pricing**.\n"
                "• Choose your pricing model:\n"
                "  - **Per Hour** (e.g. Electrician: ₹199/hour)\n"
                "  - **Per Square Foot** (e.g. Painting: ₹14/sq.ft)\n"
                "  - **Per Event / Day** (e.g. Mandap Rental: ₹45,000/day)\n"
                "• Add high-resolution photos of past work to build customer trust."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "📦 Client Bookings", "action": "sp_bookings", "payload": {}},
                    {"label": "⭐ Verified Badge", "action": "sp_verified", "payload": {}},
                ]
            }

        # Service Provider Plans
        if action == "sp_plans" or any(k in lowered for k in ["provider plan", "partner plan", "sp subscription"]):
            reply = (
                "💳 **CityNest Service Provider Membership Plans**:\n\n"
                "• **Starter Free Plan**: Standard listing in local service directory\n"
                "• **Verified Pro Plan**: ₹499/month - Verified Partner badge + 50 client leads\n"
                "• **Enterprise Venue Plan**: ₹1,499/month - Top banner feature for Marriage & Banquet Halls + unlimited inquiries."
            )
            return {
                "handled": True,
                "reply": reply,
                "data": {},
                "quick_replies": [
                    {"label": "⭐ Verified Badge", "action": "sp_verified", "payload": {}},
                    {"label": "📦 Client Bookings", "action": "sp_bookings", "payload": {}},
                ]
            }

    return {"handled": False}
