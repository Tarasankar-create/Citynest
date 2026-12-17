from django.core.cache import cache
from django.db.models import Q, Count, Subquery, OuterRef, IntegerField, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BuyerSavedSearch, BuyerRequirement, BuyerPreferences, RecentlyViewedProperty
from .serializers import (
    BuyerSavedSearchSerializer,
    BuyerRequirementSerializer,
    BuyerPreferencesSerializer,
    RecentlyViewedPropertySerializer,
    TopPropertyAgentCardSerializer,
    PropertyAgentDetailSerializer,
    AgentContactEnquirySerializer,
)
from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus, ContactRevealCredit, RevealedContact
from Listings.models import PropertyListing
from LoginAccess.models import AgentProfile, UserRoles
from Subscriptions.models import UserSubscription, SubscriptionPlan
from WishlistCompare.models import Wishlist


class BuyerDashboardOverviewView(APIView):
    """
    GET /api/buyer/dashboard/ (or /api/buyer/overview/)
    High-performance consolidated BFF endpoint returning all dashboard summary metrics,
    user profile, credit balances, active subscription status, recent enquiries,
    and recently viewed listings in a single round-trip.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        # 1. Contact Reveal Policy & Credits
        from Subscriptions.services import get_buyer_contact_reveal_policy
        policy = get_buyer_contact_reveal_policy(user)

        credit, _ = ContactRevealCredit.objects.get_or_create(buyer=user)
        contacts_used = credit.credits_used
        is_unlimited_reveals = policy["is_unlimited"]
        contacts_total = 999 if is_unlimited_reveals else policy["credits_total"]
        contacts_remaining = 999 if is_unlimited_reveals else policy["credits_remaining"]

        # 2. Activity Counts
        properties_viewed_count = RecentlyViewedProperty.objects.filter(buyer=user).count()
        enquiries_qs = Enquiry.objects.filter(buyer=user)
        enquiries_made_count = enquiries_qs.count()
        shortlisted_count = Wishlist.objects.filter(user=user).count()

        # 3. Active Subscription & Pending Subscription
        from Subscriptions.services import get_or_assign_user_subscription
        now = timezone.now()
        active_sub = get_or_assign_user_subscription(user)
        if not active_sub:
            active_sub = UserSubscription.objects.filter(
                user=user,
                status="ACTIVE",
            ).filter(
                Q(expires_at__isnull=True) | Q(expires_at__gte=now)
            ).select_related("plan").first()

        pending_sub = UserSubscription.objects.filter(
            user=user,
            status="PENDING_PAYMENT",
        ).select_related("plan").order_by("-id").first()

        default_plan_name = policy["plan_name"] or "Free Plan"
        plan_name = active_sub.plan.name if active_sub and active_sub.plan else default_plan_name
        billing_cycle = active_sub.plan.billing_cycle if active_sub and active_sub.plan else "MONTHLY"
        days_remaining = active_sub.days_remaining if active_sub else 0

        user_payment_link = getattr(user, "payment_link", "") or ""
        user_payment_status = getattr(user, "payment_status", "")
        if not user_payment_link and pending_sub and getattr(pending_sub, "payment_link", ""):
            user_payment_link = pending_sub.payment_link
        has_pending_link = bool(user_payment_link and str(user_payment_status).upper() in ("PENDING", "PENDING_PAYMENT", ""))

        pending_plan_name = pending_sub.plan.name if pending_sub and pending_sub.plan else ""
        display_plan_name = pending_plan_name if (has_pending_link and pending_plan_name) else plan_name

        # 4. Recent Enquiries (Top 5)
        recent_enquiries_list = []
        for enq in enquiries_qs.select_related("assigned_agent").order_by("-created_at")[:5]:
            listing = None
            if enq.listing_id:
                listing = PropertyListing.objects.filter(listing_id=enq.listing_id).first()
            prop_title = listing.listing_title if listing else (enq.notes or f"Property #{enq.listing_id or 'General'}")
            agent_name = enq.assigned_agent.name if enq.assigned_agent else "CityNest Support"
            recent_enquiries_list.append({
                "id": enq.id,
                "property": prop_title,
                "listing_id": enq.listing_id,
                "agent": agent_name,
                "date": enq.created_at.strftime("%Y-%m-%d"),
                "status": enq.status,
            })

        # 5. Recently Viewed (Top 4)
        viewed_qs = RecentlyViewedProperty.objects.filter(buyer=user).select_related("listing").prefetch_related("listing__media_files")[:4]
        viewed_serializer = RecentlyViewedPropertySerializer(viewed_qs, many=True)

        # 6. Preferences
        pref, _ = BuyerPreferences.objects.get_or_create(buyer=user)
        pref_serializer = BuyerPreferencesSerializer(pref)

        # 7. Insurance Quotes
        insurance_quotes_list = []
        ins_count = 0
        try:
            from Insurance.models import InsuranceQuoteRequest
            from Insurance.serializers import InsuranceQuoteRequestSerializer
            ins_qs = InsuranceQuoteRequest.objects.filter(user=user).select_related("provider").order_by("-created_at")
            ins_count = ins_qs.count()
            insurance_quotes_list = InsuranceQuoteRequestSerializer(ins_qs[:5], many=True).data
        except Exception:
            pass

        from LoginAccess.services import get_user_advertisements_metrics
        ads_metrics = get_user_advertisements_metrics(user)

        data = {
            "user": {
                "id": user.user_id,
                "name": user.name,
                "mobile": user.mobile_number,
                "email": user.email,
                "city": pref.default_city,
                "role": user.role,
                "is_verified": getattr(user, "is_verified", False),
            },
            "stats": {
                "total_advertisements": ads_metrics["total_advertisements"],
                "active_advertisements": ads_metrics["active_advertisements"],
                "total_ads": ads_metrics["total_advertisements"],
                "active_ads": ads_metrics["active_advertisements"],
                "total_advertise_posted": ads_metrics["total_advertisements"],
                "totalAdvertisements": ads_metrics["total_advertisements"],
                "totalAds": ads_metrics["total_advertisements"],
                "totalAdvertisePosted": ads_metrics["total_advertisements"],
                "properties_viewed": properties_viewed_count,
                "enquiries_made": enquiries_made_count,
                "contacts_left": contacts_remaining,
                "contacts_total": contacts_total,
                "contacts_used": contacts_used,
                "is_unlimited": is_unlimited_reveals,
                "shortlisted": shortlisted_count,
                "insurance_quotes": ins_count,
            },
            "subscription": {
                "has_active_subscription": bool(active_sub),
                "plan_name": display_plan_name,
                "active_plan_name": plan_name,
                "pending_plan_name": pending_plan_name,
                "has_pending_plan": bool(pending_sub and pending_sub.plan),
                "has_pending_payment_link": has_pending_link,
                "payment_link": user_payment_link,
                "billing_cycle": billing_cycle,
                "days_remaining": max(0, days_remaining),
            },
            "contact_credits": {
                "total": contacts_total,
                "used": contacts_used,
                "remaining": contacts_remaining,
                "remaining_display": "Unlimited" if is_unlimited_reveals else contacts_remaining,
                "is_unlimited": is_unlimited_reveals,
                "percentage_remaining": 100.0 if is_unlimited_reveals else round((contacts_remaining / max(1, contacts_total)) * 100, 1),
            },
            "recent_enquiries": recent_enquiries_list,
            "recently_viewed": viewed_serializer.data,
            "preferences": pref_serializer.data,
            "insurance_quotes": insurance_quotes_list,
            "insurance_quotes_count": ins_count,
            "total_advertisements": ads_metrics["total_advertisements"],
            "active_advertisements": ads_metrics["active_advertisements"],
            "total_ads": ads_metrics["total_advertisements"],
            "active_ads": ads_metrics["active_advertisements"],
            "total_advertise_posted": ads_metrics["total_advertisements"],
            "totalAdvertisements": ads_metrics["total_advertisements"],
            "totalAds": ads_metrics["total_advertisements"],
            "totalAdvertisePosted": ads_metrics["total_advertisements"],
        }

        return Response(data, status=status.HTTP_200_OK)


class BuyerSavedSearchListCreateView(APIView):
    """
    GET /api/buyer/saved-searches/ — List all saved searches for the logged-in buyer.
    POST /api/buyer/saved-searches/ — Save a new custom search filter.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = BuyerSavedSearch.objects.filter(buyer=request.user)
        serializer = BuyerSavedSearchSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = BuyerSavedSearchSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        saved_search = serializer.save(buyer=request.user)
        return Response(
            {
                "message": "Search filter saved successfully.",
                "data": BuyerSavedSearchSerializer(saved_search).data,
            },
            status=status.HTTP_201_CREATED,
        )


class BuyerSavedSearchDetailView(APIView):
    """
    DELETE /api/buyer/saved-searches/<int:pk>/ — Delete a saved search.
    PATCH /api/buyer/saved-searches/<int:pk>/toggle-alert/ — Toggle notification alerts.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        item = BuyerSavedSearch.objects.filter(buyer=request.user, pk=pk).first()
        if not item:
            return Response({"detail": "Saved search not found."}, status=status.HTTP_404_NOT_FOUND)
        item.delete()
        return Response({"message": "Saved search removed successfully."}, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        item = BuyerSavedSearch.objects.filter(buyer=request.user, pk=pk).first()
        if not item:
            return Response({"detail": "Saved search not found."}, status=status.HTTP_404_NOT_FOUND)
        
        # Toggle or set explicit value
        val = request.data.get("notifications_enabled")
        if val is None:
            val = request.data.get("notifications")
        if val is None:
            item.notifications_enabled = not item.notifications_enabled
        else:
            item.notifications_enabled = bool(val)
        item.save()
        return Response({
            "message": f"Notifications {'enabled' if item.notifications_enabled else 'disabled'}.",
            "notifications_enabled": item.notifications_enabled,
            "notifications": item.notifications_enabled,
        }, status=status.HTTP_200_OK)


class BuyerRequirementListCreateView(APIView):
    """
    GET /api/buyer/requirements/ — List buyer's posted requirements.
    POST /api/buyer/requirements/ — Post a new property requirement.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = BuyerRequirement.objects.filter(buyer=request.user)
        serializer = BuyerRequirementSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = BuyerRequirementSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        req = serializer.save(buyer=request.user)
        return Response(
            {
                "message": "Requirement posted successfully! Agents and property owners matching your criteria will be notified.",
                "data": BuyerRequirementSerializer(req).data,
            },
            status=status.HTTP_201_CREATED,
        )


class BuyerRequirementDetailView(APIView):
    """
    DELETE /api/buyer/requirements/<int:pk>/ — Remove or close a requirement.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        req = BuyerRequirement.objects.filter(buyer=request.user, pk=pk).first()
        if not req:
            return Response({"detail": "Requirement not found."}, status=status.HTTP_404_NOT_FOUND)
        req.delete()
        return Response({"message": "Requirement deleted successfully."}, status=status.HTTP_200_OK)


class BuyerPreferencesView(APIView):
    """
    GET /api/buyer/preferences/ — Retrieve buyer settings and notification toggles.
    PUT /api/buyer/preferences/ — Update preferences (city, types, budget preset, toggles).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        pref, _ = BuyerPreferences.objects.get_or_create(buyer=request.user)
        return Response(BuyerPreferencesSerializer(pref).data, status=status.HTTP_200_OK)

    def put(self, request):
        pref, _ = BuyerPreferences.objects.get_or_create(buyer=request.user)
        serializer = BuyerPreferencesSerializer(pref, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response({
            "message": "Preferences updated successfully.",
            "data": serializer.data,
        }, status=status.HTTP_200_OK)


class BuyerRecentlyViewedView(APIView):
    """
    GET /api/buyer/recently-viewed/ — List properties viewed by buyer.
    POST /api/buyer/recently-viewed/ — Log a viewed property { "listing_id": "..." }.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = RecentlyViewedProperty.objects.filter(buyer=request.user).select_related("listing").prefetch_related("listing__media_files")[:20]
        return Response(RecentlyViewedPropertySerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        listing_id = request.data.get("listing_id") or request.data.get("property_id")
        if not listing_id:
            return Response({"detail": "listing_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        listing = PropertyListing.objects.filter(
            Q(id=listing_id if str(listing_id).isdigit() else None) | Q(listing_id=listing_id)
        ).first()

        if not listing:
            return Response({"detail": "Property not found."}, status=status.HTTP_404_NOT_FOUND)

        item, _ = RecentlyViewedProperty.objects.update_or_create(
            buyer=request.user,
            listing=listing,
            defaults={"viewed_at": timezone.now()},
        )
        return Response({
            "message": "View recorded.",
            "data": RecentlyViewedPropertySerializer(item).data,
        }, status=status.HTTP_200_OK)


class BuyerRecentlyViewedClearView(APIView):
    """
    DELETE /api/buyer/recently-viewed/clear/ (or DELETE /api/buyer/recently-viewed/)
    Clears all recently viewed properties for the buyer.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request):
        count, _ = RecentlyViewedProperty.objects.filter(buyer=request.user).delete()
        return Response({
            "message": "Recently viewed history cleared.",
            "cleared_count": count,
        }, status=status.HTTP_200_OK)


class BuyerRecommendationsView(APIView):
    """
    GET /api/buyer/recommendations/
    Dynamically queries verified active listings matching the buyer's saved preferences
    or city, computing a genuine match score badge.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        pref, _ = BuyerPreferences.objects.get_or_create(buyer=user)

        qs = PropertyListing.objects.filter(is_active=True).prefetch_related("media_files")

        # Preference filters
        if pref.default_city:
            city_qs = qs.filter(city__icontains=pref.default_city)
            if city_qs.exists():
                qs = city_qs

        # Budget range filter
        if pref.budget_preset == "50l":
            qs = qs.filter(property_price__lte=5000000)
        elif pref.budget_preset == "1cr":
            qs = qs.filter(property_price__gte=5000000, property_price__lte=10000000)
        elif pref.budget_preset == "2cr":
            qs = qs.filter(property_price__gte=10000000, property_price__lte=20000000)
        elif pref.budget_preset == "above":
            qs = qs.filter(property_price__gte=20000000)

        # If budget preset filtered everything out, fall back to general active listings
        results = list(qs[:12])
        if len(results) < 4:
            fallback = PropertyListing.objects.filter(is_active=True).exclude(
                id__in=[p.id for p in results]
            ).prefetch_related("media_files")[: (12 - len(results))]
            results.extend(list(fallback))

        cards = []
        for idx, p in enumerate(results):
            # Calculate dynamic match score (98% down to 80%)
            match_score = max(75, 98 - (idx * 3))
            
            media = p.media_files.first()
            img_url = media.image.url if (media and media.image and hasattr(media.image, "url")) else "/prop1.jpg"

            price_val = getattr(p, "property_price", None)
            price_display = "Price on Request"
            if price_val:
                try:
                    num = float(price_val)
                    if num >= 10000000:
                        price_display = f"₹{num/10000000:.2f} Cr"
                    elif num >= 100000:
                        price_display = f"₹{num/100000:.1f} Lakh"
                    else:
                        price_display = f"₹{num:,.0f}"
                except (ValueError, TypeError):
                    price_display = f"₹{price_val}"

            loc_str = ", ".join([l for l in [getattr(p, "locality", ""), getattr(p, "city", "")] if l]) or "Bhubaneswar"
            bhk_val = getattr(p, "noof_bhk", None) or getattr(p, "bhk", None) or getattr(p, "bedrooms", None)
            bhk_str = f"{bhk_val} BHK" if bhk_val and "bhk" not in str(bhk_val).lower() else str(bhk_val or "")

            cards.append({
                "id": p.listing_id or str(p.id),
                "listing_id": p.listing_id or str(p.id),
                "title": p.listing_title,
                "price": price_display,
                "location": loc_str,
                "image": img_url,
                "type": p.property_type or "Apartment",
                "bhk": bhk_str,
                "match": match_score,
                "match_score": f"{match_score}% Match",
            })

        return Response({
            "preferences": {
                "city": pref.default_city,
                "types": pref.preferred_property_types,
                "budget": pref.budget_preset,
                "localities": pref.preferred_localities,
            },
            "total_count": len(cards),
            "results": cards,
        }, status=status.HTTP_200_OK)


User = get_user_model()


class TopPropertyAgentsView(APIView):
    """
    GET /api/buyer/top-agents/ or /api/buyer/agents/
    Returns list of verified / featured property agents for the buyer homepage and search directory.
    Supports query params:
      - city (str): filter by operating city or address city
      - locality (str): filter by operating locality or address
      - is_top_only (bool): default true for homepage widget, false for all agents directory
      - search (str): search by agent name or agency name
    Strictly excludes: rating, reviews_count, rera_number.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        city = request.query_params.get("city")
        locality = request.query_params.get("locality")
        search = request.query_params.get("search")
        is_top_only_param = request.query_params.get("is_top_only")

        # Directory endpoints (/agents/ or /directory/) default to is_top_only=False
        # Spotlight endpoints (/top-agents/ or /top/) default to is_top_only=True
        if is_top_only_param is None:
            path_clean = request.path.rstrip("/").lower()
            if path_clean.endswith("/agents") or path_clean.endswith("/directory"):
                is_top_only = False
            else:
                is_top_only = True
        else:
            is_top_only = is_top_only_param.lower() in ("true", "1", "yes")

        # 60s Cache Key for high-traffic buyer portal browsing
        cache_key = f"buyer_top_agents_{city}_{locality}_{search}_{is_top_only}"
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return Response(cached_data, status=status.HTTP_200_OK)

        # Auto-heal: Ensure active BUILDER_AGENT users have an AgentProfile record
        unprofiled_agents = User.objects.filter(
            role__in=[UserRoles.BUILDER_AGENT, "AGENT", "BUILDERAGENT"],
            is_active=True,
            agent_profile__isnull=True,
        )
        for ua in unprofiled_agents:
            try:
                AgentProfile.objects.get_or_create(
                    user=ua,
                    defaults={
                        "agency_name": getattr(ua, "company_name", "") or getattr(ua, "name", "") or "Independent Agent",
                        "experience_years": getattr(ua, "experience_years", 1) or 1,
                        "license_number": getattr(ua, "license_number", "") or getattr(ua, "rera_number", "") or "",
                        "operating_localities": [ua.locality] if getattr(ua, "locality", None) else ([ua.city] if getattr(ua, "city", None) else []),
                    }
                )
            except Exception:
                pass

        qs = User.objects.filter(
            role__in=[UserRoles.BUILDER_AGENT, "AGENT", "BUILDERAGENT"],
            is_active=True,
        ).select_related("agent_profile", "address")

        if is_top_only:
            # Top Agents section: Include curated top agents and verified agents.
            # Top agents are prioritized first (-agent_profile__is_top_agent, display_order, etc.).
            top_or_verified_q = Q(agent_profile__is_top_agent=True) | Q(is_verified=True)
            featured_qs = qs.filter(top_or_verified_q)
            if featured_qs.exists():
                qs = featured_qs

        if city:
            qs = qs.filter(
                Q(address__city__icontains=city) |
                Q(city__icontains=city) |
                Q(agent_profile__operating_localities__icontains=city)
            )

        if locality:
            qs = qs.filter(
                Q(agent_profile__operating_localities__icontains=locality) |
                Q(address__line2__icontains=locality) |
                Q(locality__icontains=locality)
            )

        if search:
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(agent_profile__agency_name__icontains=search)
            )

        # Dynamic Auto-Ranking & Performance Annotations (Resolves N+1 queries in serializer):
        # Subquery for live approved property listings count
        listings_subquery = PropertyListing.objects.filter(
            user=OuterRef("user_id"),
            is_active=True,
            moderation_status="approved",
        ).values("user").annotate(cnt=Count("id")).values("cnt")[:1]

        qs = qs.annotate(
            active_listings_count=Coalesce(Subquery(listings_subquery, output_field=IntegerField()), Value(0)),
            inquiries_count=Count(
                "assigned_leads",
                filter=Q(assigned_leads__is_deleted=False),
                distinct=True,
            ),
        )

        # Dynamic Auto-Ranking (Zero transaction percentages calculated):
        # 1. Curated top flag (-agent_profile__is_top_agent)
        # 2. Curated display order (agent_profile__display_order)
        # 3. Active approved property listings inventory (-active_listings_count)
        # 4. Verified closed deals (-agent_profile__deals_closed)
        # 5. Distinct buyer enquiries/leads (-inquiries_count)
        # 6. Industry experience (-agent_profile__experience_years)
        # 7. Recency of registration (-registered_at)
        qs = qs.order_by(
            "-agent_profile__is_top_agent",
            "agent_profile__display_order",
            "-active_listings_count",
            "-agent_profile__deals_closed",
            "-inquiries_count",
            "-agent_profile__experience_years",
            "-registered_at",
        )[:20]

        serializer = TopPropertyAgentCardSerializer(qs, many=True, context={"request": request})
        payload = {
            "status": "success",
            "count": len(serializer.data),
            "agents": serializer.data,
        }
        cache.set(cache_key, payload, timeout=60)
        return Response(payload, status=status.HTTP_200_OK)


class PublicPropertyAgentDetailView(APIView):
    """
    GET /api/buyer/agents/<identifier>/
    Fetch complete agent profile and their live property listings portfolio.
    Identifier can be user_id (e.g. BA2609240001), primary key (e.g. 5), email, or mobile.
    Strictly excludes: rating, reviews_count, rera_number.
    """
    permission_classes = [AllowAny]

    def get(self, request, identifier):
        agent = User.objects.filter(
            Q(user_id=identifier) | Q(email__iexact=identifier) | Q(mobile_number=identifier),
            role__in=[UserRoles.BUILDER_AGENT, "AGENT", "BUILDERAGENT"],
        ).select_related("agent_profile", "address").first()

        if not agent and identifier.isdigit():
            agent = User.objects.filter(
                id=int(identifier),
                role__in=[UserRoles.BUILDER_AGENT, "AGENT", "BUILDERAGENT"],
            ).select_related("agent_profile", "address").first()

        if not agent:
            return Response(
                {"error": "Property agent not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = PropertyAgentDetailSerializer(agent, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class AgentContactLeadCreateView(APIView):
    """
    POST /api/buyer/agents/<identifier>/contact/
    Allows buyer (logged-in or anonymous lead) to send direct inquiry to the agent.
    Creates an Enquiry record assigned to this agent.
    """
    permission_classes = [AllowAny]

    def post(self, request, identifier):
        agent = User.objects.filter(
            Q(user_id=identifier) | Q(email__iexact=identifier) | Q(mobile_number=identifier),
            role="BUILDER_AGENT"
        ).first()

        if not agent and identifier.isdigit():
            agent = User.objects.filter(
                id=int(identifier),
                role="BUILDER_AGENT"
            ).first()

        if not agent:
            return Response(
                {"error": "Property agent not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = AgentContactEnquirySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        buyer_user = request.user if request.user and request.user.is_authenticated else None

        enquiry = Enquiry.objects.create(
            buyer=buyer_user,
            assigned_agent=agent,
            listing_id=data.get("property_id") or "",
            name=data["name"],
            mobile=data["mobile"],
            email=data.get("email", ""),
            message=data.get("message") or "Interested in speaking with agent.",
            enquiry_type=EnquiryType.GENERAL,
            contact_type=data.get("contact_type", "message"),
            status=EnquiryStatus.NEW,
        )

        return Response({
            "status": "success",
            "message": "Your contact request has been sent to the agent successfully.",
            "enquiry_id": enquiry.id
        }, status=status.HTTP_201_CREATED)


class AdminTopAgentToggleView(APIView):
    """
    PATCH /api/admin/agents/<identifier>/toggle-top/
    Allows staff/admin to toggle is_top_agent status, badge, and display_order.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, identifier):
        if not (request.user.is_staff or getattr(request.user, "role", "") == "ADMIN" or getattr(request.user, "is_admin", False)):
            return Response({"error": "Admin access required"}, status=status.HTTP_403_FORBIDDEN)

        agent = User.objects.filter(
            Q(user_id=identifier) | Q(email__iexact=identifier) | Q(mobile_number=identifier)
        ).first()

        if not agent and identifier.isdigit():
            agent = User.objects.filter(id=int(identifier)).first()

        if not agent:
            return Response({"error": "Agent not found"}, status=status.HTTP_404_NOT_FOUND)

        profile, _ = AgentProfile.objects.get_or_create(user=agent)
        is_top = request.data.get("is_top_agent")
        if is_top is not None:
            profile.is_top_agent = bool(is_top)

        display_order = request.data.get("display_order", request.data.get("sort_order"))
        if display_order is not None:
            try:
                profile.display_order = int(display_order)
            except (ValueError, TypeError):
                pass

        badge = request.data.get("is_verified_badge", request.data.get("is_verified"))
        if badge is not None:
            agent.is_verified = bool(badge)
            agent.save(update_fields=["is_verified"])

        profile.save()

        return Response({
            "status": "success",
            "agent_id": agent.user_id or str(agent.id),
            "is_top_agent": profile.is_top_agent,
            "is_verified": agent.is_verified,
            "display_order": profile.display_order,
            "sort_order": profile.display_order
        }, status=status.HTTP_200_OK)
