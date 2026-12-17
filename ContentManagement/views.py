from django.shortcuts import render
from django.utils import timezone
from django.db.models import F, Q
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from LoginAccess.permissions import IsPlatformAdmin

from .models import (
    AdCallbackRequest,
    AdCallbackStatus,
    BannerCampaign,
    CityMarketOverview,
    ContactUsStatus,
    ContactUsSubmission,
    HotTopic,
    LocalityPriceTrend,
    NewsArticle,
    NewsletterSubscriber,
    PriceAlertSubscription,
    PropertyGuidance,
    TermsAndCondition,
)
from .serializers import (
    AdCallbackCreateSerializer,
    AdCallbackRequestSerializer,
    AdminBannerCampaignSerializer,
    AdminContactUsSerializer,
    AdminHotTopicSerializer,
    AdminNewsArticleSerializer,
    AdminPropertyGuidanceSerializer,
    AdminTermsAndConditionSerializer,
    BannerCampaignSerializer,
    BuyerContactUsHistorySerializer,
    ContactUsCreateSerializer,
    PublicBannerDetailSerializer,
    check_is_own_banner,
    CityMarketOverviewSerializer,
    HotTopicSerializer,
    LocalityPriceTrendSerializer,
    NewsArticleDetailSerializer,
    NewsArticleListSerializer,
    NewsletterSubscribeSerializer,
    PriceAlertSubscriptionSerializer,
    PublicPropertyGuidanceSerializer,
    PublicTermsAndConditionSerializer,
)
from .queue_services import sync_and_promote_banner_queue, get_max_active_banner_slots


class PublicNewsArticleListView(APIView):
    """
    GET /api/content/news/ — Public list of articles.
    Filters: ?category=Market Trends&topic=smart-city&featured=true&search=Patia
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = NewsArticle.objects.filter(is_published=True).select_related("hot_topic")

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category__iexact=category)

        topic = request.query_params.get("topic")
        if topic:
            matched_topics = HotTopic.objects.filter(
                Q(slug__iexact=topic) | Q(title__icontains=topic),
                is_active=True,
            )
            topic_categories = {
                category
                for hot_topic in matched_topics
                for category in (hot_topic.categories or [])
                if category
            }
            topic_filter = Q(hot_topic__in=matched_topics)
            if topic_categories:
                topic_filter |= Q(category__in=topic_categories)
            qs = qs.filter(topic_filter)

        if request.query_params.get("featured") == "true":
            qs = qs.filter(is_featured=True)

        if request.query_params.get("trending") == "true":
            qs = qs.filter(is_trending=True)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(news_link__icontains=search)
                | Q(excerpt__icontains=search)
                | Q(content__icontains=search)
            )

        qs = qs.order_by("-published_at", "-id")
        serializer = NewsArticleListSerializer(qs, many=True, context={"request": request})
        return Response({
            "total_count": qs.count(),
            "results": serializer.data,
        })


class PublicNewsArticleDetailView(APIView):
    """
    GET /api/content/news/<id_or_slug>/ — Full article details with views count auto-increment.
    """
    permission_classes = [AllowAny]

    def get(self, request, identifier):
        article = NewsArticle.objects.filter(
            Q(slug__iexact=identifier) | Q(id=identifier if str(identifier).isdigit() else None),
            is_published=True,
        ).select_related("hot_topic").first()

        if not article:
            return Response({"detail": "Article not found."}, status=status.HTTP_404_NOT_FOUND)

        NewsArticle.objects.filter(pk=article.pk).update(views_count=F("views_count") + 1)
        article.refresh_from_db(fields=["views_count"])

        serializer = NewsArticleDetailSerializer(article, context={"request": request})
        return Response(serializer.data)


class HotTopicListView(APIView):
    """GET /api/content/hot-topics/ — List all active hot topics."""
    permission_classes = [AllowAny]

    def get(self, request):
        topics = HotTopic.objects.filter(is_active=True).prefetch_related("articles")
        serializer = HotTopicSerializer(topics, many=True, context={"request": request})
        return Response(serializer.data)


class RatesAndTrendsDashboardView(APIView):
    """
    GET /api/content/rates-and-trends/
    Powers the complete RatesAndTrends.jsx page across all 4 tabs.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        city = request.query_params.get("city", "Bhubaneswar")
        property_type = request.query_params.get("property_type", "residential")

        overview, _ = CityMarketOverview.objects.get_or_create(
            city_name=city,
            defaults={
                "avg_residential_price": 3900.00,
                "residential_change_yoy": 5.40,
                "avg_commercial_price": 5200.00,
                "commercial_change_yoy": 4.00,
                "market_growth_percentage": 6.20,
                "active_listings_count": "2,450+",
                "market_summary_text": (
                    f"The {city} real estate market has shown resilience and steady growth over the past year. "
                    "Residential properties have appreciated by approximately 5.4% year-over-year."
                ),
                "yearly_price_history": [
                    {"year": "2019", "residential": 3200, "commercial": 4500, "change": 8.5},
                    {"year": "2020", "residential": 3100, "commercial": 4400, "change": -3.1},
                    {"year": "2021", "residential": 3300, "commercial": 4600, "change": 6.5},
                    {"year": "2022", "residential": 3500, "commercial": 4800, "change": 6.1},
                    {"year": "2023", "residential": 3700, "commercial": 5000, "change": 5.7},
                    {"year": "2024", "residential": 3900, "commercial": 5200, "change": 5.4},
                ],
            }
        )

        localities_qs = LocalityPriceTrend.objects.filter(city_name__iexact=city, is_active=True)
        if property_type and property_type != "all":
            localities_qs = localities_qs.filter(property_category=property_type)

        localities_data = LocalityPriceTrendSerializer(localities_qs, many=True).data

        return Response({
            "city": city,
            "overview": CityMarketOverviewSerializer(overview).data,
            "localities": localities_data,
            "top_performing": [loc for loc in localities_data if loc.get("rank") in (1, 2, 3)],
        })


class PriceAlertCreateView(APIView):
    """POST /api/content/price-alerts/ — Subscribe to target price alerts."""
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PriceAlertSubscriptionSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        alert = serializer.save()
        return Response({
            "message": "Price alert set successfully! You will be notified when prices match your criteria.",
            "data": PriceAlertSubscriptionSerializer(alert).data,
        }, status=status.HTTP_201_CREATED)


from .models import (
    BannerCampaign,
    BannerPlacement,
    BannerQueueStatus,
    CityMarketOverview,
    HotTopic,
    LocalityPriceTrend,
    NewsArticle,
    NewsletterSubscriber,
    PriceAlertSubscription,
    PropertyGuidance,
    TermsAndCondition,
)
from .queue_services import sync_and_promote_banner_queue


class ActiveBannerListView(APIView):
    """
    GET /api/content/banners/active/ — Active banners for hero slider or featured sections.
    Features:
    - Strict 6-slot limit for Buyer Home Page horizontal auto-scroll slider.
    - Highest plan ad displays first (Slot 1 = highest plan price).
    - Automatically expires outdated ads and promotes queued ads.
    - Atomically tracks impressions count.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        placement = request.query_params.get("placement") or BannerPlacement.HOMEPAGE_HERO
        city = request.query_params.get("city")
        locality = request.query_params.get("locality")
        configured_max = get_max_active_banner_slots()
        try:
            raw_limit = request.query_params.get("limit")
            if raw_limit is not None:
                limit = max(1, min(int(raw_limit), configured_max))
            else:
                limit = configured_max
        except (ValueError, TypeError):
            limit = configured_max

        # Synchronize priority queue and auto-promote queued banners
        active_banners = sync_and_promote_banner_queue(
            placement=placement,
            city=city,
            locality=locality,
            max_active_slots=limit,
        )

        # Atomically increment impressions count
        served_ids = [b.id for b in active_banners]
        if served_ids:
            BannerCampaign.objects.filter(id__in=served_ids).update(
                impressions_count=F("impressions_count") + 1
            )

        serializer = BannerCampaignSerializer(active_banners, many=True, context={"request": request})
        return Response(serializer.data)


class BannerClickView(APIView):
    """POST /api/content/banners/<id>/click/ or GET /api/content/banners/<id>/click/ — Track banner ad click & return destination."""
    permission_classes = [AllowAny]

    def _handle_click(self, request, identifier):
        banner = None
        if identifier is not None:
            if str(identifier).isdigit():
                banner = BannerCampaign.objects.filter(id=int(identifier)).first()
            if not banner:
                banner = BannerCampaign.objects.filter(property_requests__request_id__iexact=str(identifier)).first()
        if not banner:
            return Response({"detail": "Banner not found."}, status=status.HTTP_404_NOT_FOUND)
        BannerCampaign.objects.filter(pk=banner.pk).update(clicks_count=F("clicks_count") + 1)
        banner.refresh_from_db()
        target_destination = banner.target_url or f"/ads/{banner.id}"
        return Response({
            "message": "Click tracked successfully.",
            "target_url": target_destination,
            "targetUrl": target_destination,
            "banner": PublicBannerDetailSerializer(banner, context={"request": request}).data,
        })

    def post(self, request, banner_id=None, request_id=None):
        return self._handle_click(request, request_id or banner_id)

    def get(self, request, banner_id=None, request_id=None):
        return self._handle_click(request, request_id or banner_id)


class BannerImpressionView(APIView):
    """POST /api/content/banners/<id>/impression/ or GET /api/content/banners/<id>/impression/ — Track banner ad impression/view."""
    permission_classes = [AllowAny]

    def _handle_impression(self, request, identifier):
        banner = None
        if identifier is not None:
            if str(identifier).isdigit():
                banner = BannerCampaign.objects.filter(id=int(identifier)).first()
            if not banner:
                banner = BannerCampaign.objects.filter(property_requests__request_id__iexact=str(identifier)).first()
        if not banner:
            return Response({"detail": "Banner not found."}, status=status.HTTP_404_NOT_FOUND)

        BannerCampaign.objects.filter(pk=banner.pk).update(impressions_count=F("impressions_count") + 1)
        banner.refresh_from_db()
        return Response({
            "message": "Impression tracked successfully.",
            "banner_id": banner.id,
            "views_count": banner.impressions_count,
            "viewsCount": banner.impressions_count,
        })

    def post(self, request, banner_id=None, request_id=None):
        return self._handle_impression(request, request_id or banner_id)

    def get(self, request, banner_id=None, request_id=None):
        return self._handle_impression(request, request_id or banner_id)


class PublicBannerDetailView(APIView):
    """
    GET /api/content/banners/<int:banner_id>/
    GET /api/content/ads/<int:banner_id>/
    Public endpoint for buyers and guests to view full advertisement details.
    """
    permission_classes = [AllowAny]

    def get(self, request, banner_id=None, identifier=None):
        lookup = banner_id or identifier
        banner = None
        if lookup is not None:
            if str(lookup).isdigit():
                banner = BannerCampaign.objects.select_related("user").filter(pk=int(lookup)).first()
            if not banner:
                banner = BannerCampaign.objects.select_related("user").filter(property_requests__request_id__iexact=str(lookup)).first()

        if not banner:
            return Response({"detail": "Advertisement banner not found."}, status=status.HTTP_404_NOT_FOUND)

        from django.utils import timezone
        if not banner.is_active or (banner.end_date and banner.end_date < timezone.localdate()):
            return Response(
                {"detail": "This advertisement has expired or is no longer active."},
                status=status.HTTP_410_GONE,
            )

        user = request.user if (request.user and request.user.is_authenticated) else None
        role_str = str(getattr(user, "role", "")).upper() if user else ""
        is_admin = bool(
            user and (user.is_staff or user.is_superuser or "ADMIN" in role_str or role_str in ("ADMIN", "SUPER_ADMIN"))
        )
        if user and (is_admin or check_is_own_banner(banner, request)):
            return Response(AdminBannerCampaignSerializer(banner, context={"request": request}).data)

        from django.utils import timezone
        if not banner.is_active or (banner.end_date and banner.end_date < timezone.localdate()):
            return Response(
                {"detail": "This advertisement has expired or is no longer active."},
                status=status.HTTP_410_GONE,
            )

        # Increment impressions count for public viewer
        BannerCampaign.objects.filter(pk=banner.pk).update(impressions_count=F("impressions_count") + 1)
        banner.refresh_from_db(fields=["impressions_count"])
        return Response(PublicBannerDetailSerializer(banner, context={"request": request}).data)


class BannerAdEnquiryView(APIView):
    """
    POST /api/content/banners/<int:banner_id>/enquiry/
    POST /api/content/ads/<int:banner_id>/enquiry/
    Allows buyers/visitors to submit an enquiry or lead directly on a published advertisement.
    Body:
    {
        "name": "Buyer Name",
        "mobile": "9876543210",
        "email": "buyer@example.com",
        "message": "I am interested in this advertisement."
    }
    """
    permission_classes = [AllowAny]

    def post(self, request, banner_id=None):
        banner = None
        if banner_id is not None:
            if str(banner_id).isdigit():
                banner = BannerCampaign.objects.select_related("user").filter(pk=int(banner_id)).first()
            if not banner:
                banner = BannerCampaign.objects.select_related("user").filter(property_requests__request_id__iexact=str(banner_id)).first()

        if not banner:
            return Response({"detail": "Advertisement banner not found."}, status=status.HTTP_404_NOT_FOUND)

        from django.utils import timezone
        if not banner.is_active or (banner.end_date and banner.end_date < timezone.localdate()):
            return Response(
                {"detail": "This advertisement has expired or is no longer active."},
                status=status.HTTP_410_GONE,
            )

        data = request.data
        buyer_user = request.user if (request.user and request.user.is_authenticated) else None

        name = (data.get("name") or (getattr(buyer_user, "name", "") if buyer_user else "") or "").strip()
        mobile = (
            data.get("mobile")
            or data.get("phone")
            or (getattr(buyer_user, "mobile_number", "") if buyer_user else "")
            or ""
        ).strip()
        email = (data.get("email") or (getattr(buyer_user, "email", "") if buyer_user else "") or "").strip()

        is_callback = (
            "request-callback" in (request.path or "").lower()
            or str(data.get("enquiry_type", "")).upper() == "CALL"
            or bool(data.get("request_callback"))
        )
        default_msg = (
            f"Hi, please call me back regarding your advertisement '{banner.title}'."
            if is_callback
            else f"Hi, I am interested in your advertisement '{banner.title}'."
        )
        message = (data.get("message") or default_msg).strip()

        if not name:
            return Response({"detail": "Name is required."}, status=status.HTTP_400_BAD_REQUEST)
        if not mobile:
            return Response({"detail": "Mobile number is required."}, status=status.HTTP_400_BAD_REQUEST)
        if not email:
            return Response({"detail": "Email address is required."}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Duplicate / spam guard (24-hour cooldown per banner + mobile/buyer)
        from datetime import timedelta
        from django.utils import timezone
        from Enquiry.models import Enquiry, EnquiryType, EnquiryStatus

        cooldown_cutoff = timezone.now() - timedelta(hours=24)
        dup_q = Q(mobile=mobile)
        if buyer_user:
            dup_q |= Q(buyer=buyer_user)
        if Enquiry.objects.filter(
            listing_id=f"AD-{banner.id}",
            created_at__gte=cooldown_cutoff,
        ).filter(dup_q).exists():
            return Response(
                {"detail": "You have already submitted a request for this advertisement recently. The advertiser will contact you shortly."},
                status=status.HTTP_409_CONFLICT,
            )

        # 2. Increment clicks count
        BannerCampaign.objects.filter(pk=banner.pk).update(clicks_count=F("clicks_count") + 1)

        # 3. Identify buyer user if not authenticated
        if not buyer_user and (mobile or email):
            from LoginAccess.models import Admin
            lookup_q = Q()
            if mobile:
                short_mob = mobile[-10:] if len(mobile) >= 10 else mobile
                lookup_q |= Q(mobile_number__endswith=short_mob)
            if email:
                lookup_q |= Q(email__iexact=email)
            buyer_user = Admin.objects.filter(lookup_q).first()

        # 4. Create Enquiry record
        enquiry_type = EnquiryType.CALL if is_callback else EnquiryType.GENERAL
        enquiry = Enquiry.objects.create(
            listing_id=f"AD-{banner.id}",
            buyer=buyer_user,
            name=name,
            mobile=mobile,
            email=email,
            message=message,
            enquiry_type=enquiry_type,
            city=banner.target_city or "",
            status=EnquiryStatus.NEW,
        )

        # 4. In-App Notification to advertiser
        advertiser_user = banner.user
        if not advertiser_user:
            req = banner.property_requests.first()
            if req and req.user:
                advertiser_user = req.user

        if advertiser_user:
            try:
                from LoginAccess.models import InAppNotification, NotificationType
                notif_title = "New Callback Request! 📞" if is_callback else "New Ad Enquiry Received! 📬"
                action_label = "callback request" if is_callback else "enquiry"
                notif_msg = (
                    f"New {action_label} for your ad '{banner.title}' from {name} "
                    f"(Phone: {mobile}, Email: {email}): \"{message[:120]}\""
                )
                InAppNotification.send_notification(
                    recipient=advertiser_user,
                    title=notif_title,
                    message=notif_msg,
                    notification_type=NotificationType.LEAD,
                    action_url="/enquiries",
                )
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning("Failed to dispatch in-app notification for ad enquiry: %s", e)

        # 6. Email notification to advertiser (best-effort)
        advertiser_email_addr = (
            getattr(banner, "advertiser_email", None)
            or (getattr(advertiser_user, "email", None) if advertiser_user else None)
        )
        if advertiser_email_addr:
            try:
                from django.core.mail import send_mail
                from django.conf import settings as django_settings
                subject_prefix = "Callback Request" if is_callback else "New Enquiry"
                send_mail(
                    subject=f"{subject_prefix} for your ad: {banner.title}",
                    message=(
                        f"Hello {banner.advertiser_name or (advertiser_user.name if advertiser_user else 'Advertiser')},\n\n"
                        f"You have received a new {'callback request' if is_callback else 'enquiry'} for your advertisement '{banner.title}'.\n\n"
                        f"Buyer Name: {name}\n"
                        f"Phone: {mobile}\n"
                        f"Email: {email}\n"
                        f"Message: {message}\n\n"
                        f"Please log in to your CityNest dashboard to respond."
                    ),
                    from_email=getattr(django_settings, "DEFAULT_FROM_EMAIL", "noreply@citynest.in"),
                    recipient_list=[advertiser_email_addr],
                    fail_silently=True,
                )
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning("Failed to send email notification for ad enquiry: %s", e)

        return Response({
            "success": True,
            "message": "Enquiry submitted successfully. The advertiser has been notified.",
            "enquiry_id": enquiry.id,
            "advertiser": {
                "name": banner.advertiser_name,
                "phone": banner.advertiser_phone,
                "email": banner.advertiser_email,
            },
        }, status=status.HTTP_201_CREATED)


class NewsletterSubscribeView(APIView):
    """
    POST /api/content/newsletter/subscribe/ — Subscribe to newsletter digest.
    Also handles:
    - POST /api/newsletter/subscribe/
    - POST /api/news/subscribe/
    - POST /api/news/newsletter/
    Accepts: { email, name (optional), source (optional) }
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = NewsletterSubscribeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        email = serializer.validated_data["email"].lower().strip()
        subscriber, created = NewsletterSubscriber.objects.get_or_create(email=email)
        if not subscriber.is_active:
            subscriber.is_active = True
            subscriber.save(update_fields=["is_active"])
        return Response({
            "success": True,
            "subscribed": True,
            "message": "Thank you for subscribing to CityNest Real Estate Digest! You'll receive weekly real estate news in your inbox.",
            "email": subscriber.email,
            "is_new_subscriber": created,
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    def delete(self, request):
        """DELETE /api/content/newsletter/subscribe/ — Unsubscribe by email."""
        email = (
            request.data.get("email")
            or request.query_params.get("email")
            or ""
        ).lower().strip()
        if not email:
            return Response({"email": ["Email is required to unsubscribe."]}, status=status.HTTP_400_BAD_REQUEST)
        subscriber = NewsletterSubscriber.objects.filter(email=email).first()
        if not subscriber:
            return Response({"message": "Email not found in our subscriber list."}, status=status.HTTP_404_NOT_FOUND)
        subscriber.is_active = False
        subscriber.save(update_fields=["is_active"])
        return Response({"success": True, "message": f"{email} has been unsubscribed successfully."}, status=status.HTTP_200_OK)


# ==============================================================================
# Admin Content Management APIs (/api/content/admin/...)
# ==============================================================================

class AdminNewsArticleListCreateView(APIView):
    """
    GET  /api/content/admin/articles/ — List all articles with search, status filters & summary KPIs.
    POST /api/content/admin/articles/ — Create a new news article (requires title, description, news_link).
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = NewsArticle.objects.all().order_by("-published_at", "-id")

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(news_link__icontains=search)
                | Q(excerpt__icontains=search)
                | Q(content__icontains=search)
            )

        status_param = request.query_params.get("status")
        if status_param and status_param.lower() != "all":
            qs = qs.filter(status__iexact=status_param)

        all_articles = NewsArticle.objects.all()
        summary = {
            "total_articles": all_articles.count(),
            "totalArticles": all_articles.count(),
            "published_articles": all_articles.filter(status="published").count(),
            "publishedArticles": all_articles.filter(status="published").count(),
            "total_views": sum(a.views_count for a in all_articles),
            "totalViews": sum(a.views_count for a in all_articles),
        }

        serializer = AdminNewsArticleSerializer(qs, many=True, context={"request": request})
        return Response({"summary": summary, "count": qs.count(), "results": serializer.data})

    def post(self, request):
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        serializer = AdminNewsArticleSerializer(data=data, context={"request": request})
        if serializer.is_valid():
            article = serializer.save()
            return Response(
                AdminNewsArticleSerializer(article, context={"request": request}).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AdminNewsArticleDetailView(APIView):
    """
    GET/PUT/PATCH/DELETE /api/content/admin/articles/<id_or_slug>/
    Enables viewing, editing/updating (PUT/PATCH), and deleting news articles.
    """
    permission_classes = [IsPlatformAdmin]

    def get_object(self, identifier):
        return NewsArticle.objects.filter(
            Q(slug__iexact=identifier) | Q(id=identifier if str(identifier).isdigit() else None)
        ).first()

    def get(self, request, identifier):
        article = self.get_object(identifier)
        if not article:
            return Response({"detail": "Article not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminNewsArticleSerializer(article, context={"request": request}).data)

    def put(self, request, identifier):
        article = self.get_object(identifier)
        if not article:
            return Response({"detail": "Article not found."}, status=status.HTTP_404_NOT_FOUND)
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        serializer = AdminNewsArticleSerializer(article, data=data, partial=False, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, identifier):
        article = self.get_object(identifier)
        if not article:
            return Response({"detail": "Article not found."}, status=status.HTTP_404_NOT_FOUND)
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        serializer = AdminNewsArticleSerializer(article, data=data, partial=True, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, identifier):
        article = self.get_object(identifier)
        if not article:
            return Response({"detail": "Article not found."}, status=status.HTTP_404_NOT_FOUND)
        article_id = article.id
        article.delete()
        return Response({
            "success": True,
            "message": "Article deleted successfully.",
            "deleted_id": article_id,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# Admin Banner Campaign CRUD (/api/content/admin/banners/)
# ==============================================================================

class AdminBannerListCreateView(APIView):
    """
    GET  /api/content/admin/banners/ — List all banner campaigns with optional filters & summary KPIs (Admin sees all; individual user sees their own).
    POST /api/content/admin/banners/ — Create a new banner campaign (Admin only).

    Query filters: ?search=&placement=&city=&plan=&is_active=true|false
    """
    permission_classes = [IsAuthenticated]

    def _is_admin(self, user):
        role_str = str(getattr(user, "role", "")).upper()
        return bool(
            getattr(user, "is_admin", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
            or "ADMIN" in role_str
            or "SUPER" in role_str
            or role_str in ("ADMIN", "SUPER_ADMIN", "SUPERADMIN", "SUPERUSER", "PLATFORM_ADMIN", "STAFF")
        )

    def get(self, request):
        user = request.user
        is_admin = self._is_admin(user)

        # Synchronize priority queue across placements before listing
        placement_filter = request.query_params.get("placement")
        if placement_filter and placement_filter.lower() != "all":
            sync_and_promote_banner_queue(placement=placement_filter)
        else:
            for p_choice in (
                BannerPlacement.HOMEPAGE_HERO,
                BannerPlacement.SEARCH_SIDEBAR,
                BannerPlacement.NEWS_TOP,
                BannerPlacement.FEATURED_SECTION,
            ):
                sync_and_promote_banner_queue(placement=p_choice)

        user_filter = Q(user=user)
        if getattr(user, "email", None):
            user_filter |= Q(advertiser_email__iexact=user.email)
            user_filter |= Q(property_requests__submitter_email__iexact=user.email)
        user_filter |= Q(property_requests__user=user)
        my_banners = BannerCampaign.objects.filter(user_filter).distinct()
        my_count = my_banners.count()

        only_my = (
            request.query_params.get("my", "").lower() in ("true", "1")
            or request.query_params.get("filter") == "my"
            or "my-banners" in request.path
            or request.path.endswith("/my/")
        )

        if is_admin and not only_my:
            qs = BannerCampaign.objects.all().select_related("user")
            all_banners = BannerCampaign.objects.all()
        elif only_my:
            qs = my_banners.select_related("user")
            all_banners = my_banners
        else:
            # Individual user: show all active banners posted on home screen, plus user's own banners
            qs = BannerCampaign.objects.filter(Q(is_active=True) | user_filter).select_related("user")
            all_banners = BannerCampaign.objects.filter(is_active=True)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(advertiser_name__icontains=search)
                | Q(target_city__icontains=search)
            )

        placement = request.query_params.get("placement")
        if placement and placement.lower() != "all":
            qs = qs.filter(placement__iexact=placement)

        city = request.query_params.get("city")
        if city and city.lower() != "all cities":
            qs = qs.filter(target_city__iexact=city)

        plan = request.query_params.get("plan")
        if plan and plan.lower() != "all":
            qs = qs.filter(banner_plan__iexact=plan)

        today = timezone.localdate()

        # Filter by is_active / isActive (treat empty, "all", "any" as no filter)
        is_active = request.query_params.get("is_active") or request.query_params.get("isActive")
        if is_active is not None and is_active.strip().lower() not in ("all", "any", ""):
            qs = qs.filter(is_active=(is_active.strip().lower() in ("true", "1", "yes")))

        # Filter by status / queue_status / queueStatus
        status_param = (
            request.query_params.get("status")
            or request.query_params.get("queue_status")
            or request.query_params.get("queueStatus")
            or ""
        ).strip().lower()

        if status_param and status_param not in ("all", "any"):
            if status_param in ("active", "live"):
                qs = qs.filter(
                    is_active=True,
                    queue_status=BannerQueueStatus.ACTIVE,
                    end_date__gte=today,
                )
            elif status_param in ("queued", "waiting", "in_queue"):
                qs = qs.filter(queue_status=BannerQueueStatus.QUEUED)
            elif status_param in ("expired", "completed"):
                qs = qs.filter(Q(queue_status=BannerQueueStatus.EXPIRED) | Q(end_date__lt=today))
            elif status_param in ("paused",):
                qs = qs.filter(queue_status=BannerQueueStatus.PAUSED)
            else:
                qs = qs.filter(queue_status__iexact=status_param)

        live_banners_count = all_banners.filter(
            is_active=True,
            queue_status=BannerQueueStatus.ACTIVE,
            end_date__gte=today,
        ).count()
        queued_banners_count = all_banners.filter(
            queue_status=BannerQueueStatus.QUEUED,
        ).count()
        expired_banners_count = all_banners.filter(
            Q(queue_status=BannerQueueStatus.EXPIRED) | Q(end_date__lt=today)
        ).count()
        paused_banners_count = all_banners.filter(
            queue_status=BannerQueueStatus.PAUSED
        ).count()
        active_banners_count = all_banners.filter(is_active=True).count()
        total_banners_count = all_banners.count()

        admin_or_my_count = my_count if (not is_admin or my_count > 0) else live_banners_count

        from .queue_services import get_banner_capacity_status
        banner_capacity = get_banner_capacity_status()

        summary = {
            "total_banners": total_banners_count,
            "totalBanners": total_banners_count,
            "total_ads": total_banners_count,
            "totalAds": total_banners_count,
            "active_banners": active_banners_count,
            "activeBanners": active_banners_count,
            "active_banners_count": active_banners_count,
            "activeBannersCount": active_banners_count,
            "active_ads": active_banners_count,
            "activeAds": active_banners_count,
            "active_ads_count": active_banners_count,
            "activeAdsCount": active_banners_count,
            "live_banners": live_banners_count,
            "liveBanners": live_banners_count,
            "live_banners_count": live_banners_count,
            "liveBannersCount": live_banners_count,
            "live_ads": live_banners_count,
            "liveAds": live_banners_count,
            "live_ads_count": live_banners_count,
            "liveAdsCount": live_banners_count,
            "queued_banners_count": queued_banners_count,
            "queuedBannersCount": queued_banners_count,
            "expired_banners_count": expired_banners_count,
            "expiredBannersCount": expired_banners_count,
            "paused_banners_count": paused_banners_count,
            "pausedBannersCount": paused_banners_count,
            "total_views": sum(b.impressions_count for b in all_banners),
            "totalViews": sum(b.impressions_count for b in all_banners),
            "total_views_count": sum(b.impressions_count for b in all_banners),
            "totalViewsCount": sum(b.impressions_count for b in all_banners),
            "total_impressions": sum(b.impressions_count for b in all_banners),
            "totalImpressions": sum(b.impressions_count for b in all_banners),
            "total_clicks": sum(b.clicks_count for b in all_banners),
            "totalClicks": sum(b.clicks_count for b in all_banners),
            "total_clicks_count": sum(b.clicks_count for b in all_banners),
            "totalClicksCount": sum(b.clicks_count for b in all_banners),
            "overall_ctr": round((sum(b.clicks_count for b in all_banners) / sum(b.impressions_count for b in all_banners) * 100), 2) if sum(b.impressions_count for b in all_banners) > 0 else 0.0,
            "overallCtr": round((sum(b.clicks_count for b in all_banners) / sum(b.impressions_count for b in all_banners) * 100), 2) if sum(b.impressions_count for b in all_banners) > 0 else 0.0,
            "posted_banners_count": admin_or_my_count,
            "postedBanners": admin_or_my_count,
            "postedBannersCount": admin_or_my_count,
            "my_banners_count": admin_or_my_count,
            "myBannersCount": admin_or_my_count,
            "has_my_banner": my_count > 0 or (is_admin and live_banners_count > 0),
            "hasMyBanner": my_count > 0 or (is_admin and live_banners_count > 0),
            "has_posted_banner": my_count > 0 or (is_admin and live_banners_count > 0),
            "hasPostedBanner": my_count > 0 or (is_admin and live_banners_count > 0),
            "is_one_or_not": admin_or_my_count >= 1,
            "isOneOrNot": admin_or_my_count >= 1,
            "live_slots": live_banners_count,
            "liveSlots": live_banners_count,
            "slots_live": live_banners_count,
            "slotsLive": live_banners_count,
            "occupied_slots": live_banners_count,
            "occupiedSlots": live_banners_count,
        }

        serializer = AdminBannerCampaignSerializer(qs, many=True, context={"request": request})
        return Response({
            "success": True,
            "summary": summary,
            "kpis": summary,
            "count": qs.count(),
            "total": qs.count(),
            "banner_capacity": banner_capacity,
            "bannerCapacity": banner_capacity,
            "live_banners_count": live_banners_count,
            "liveBannersCount": live_banners_count,
            "live_slots": live_banners_count,
            "liveSlots": live_banners_count,
            "slots_live": live_banners_count,
            "slotsLive": live_banners_count,
            "occupied_slots": live_banners_count,
            "occupiedSlots": live_banners_count,
            "active_banners_count": active_banners_count,
            "activeBannersCount": active_banners_count,
            "posted_banners_count": admin_or_my_count,
            "postedBannersCount": admin_or_my_count,
            "my_banners_count": admin_or_my_count,
            "myBannersCount": admin_or_my_count,
            "has_my_banner": summary["has_my_banner"],
            "hasMyBanner": summary["hasMyBanner"],
            "is_one_or_not": summary["is_one_or_not"],
            "isOneOrNot": summary["isOneOrNot"],
            "total_views": summary["total_views"],
            "totalViews": summary["totalViews"],
            "total_clicks": summary["total_clicks"],
            "totalClicks": summary["totalClicks"],
            "overall_ctr": summary["overall_ctr"],
            "overallCtr": summary["overallCtr"],
            "results": serializer.data,
            "data": serializer.data,
        })

    def post(self, request):
        if not self._is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        # Accept image under 'image', 'bannerImage', or 'banner_image'
        for key in ("image", "bannerImage", "banner_image"):
            if key in request.FILES:
                data["banner_image"] = request.FILES[key]
                break

        serializer = AdminBannerCampaignSerializer(data=data, context={"request": request})
        if serializer.is_valid():
            banner = serializer.save()
            # Synchronize queue and promote if active slots are open (< 6)
            sync_and_promote_banner_queue(placement=banner.placement, city=banner.target_city)
            banner.refresh_from_db()
            return Response(
                AdminBannerCampaignSerializer(banner, context={"request": request}).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AdminBannerDetailView(APIView):
    """
    GET    /api/content/admin/banners/<id>/ or /api/content/banners/<id>/ — Retrieve banner (Admin/Owner get full CRUD data, Buyers get public ad details).
    PUT    /api/content/admin/banners/<id>/ — Full update (Admin only).
    PATCH  /api/content/admin/banners/<id>/ — Partial update (Admin only).
    DELETE /api/content/admin/banners/<id>/ — Delete banner (Admin only).
    """
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    def _is_admin(self, user):
        role_str = str(getattr(user, "role", "")).upper()
        return bool(
            getattr(user, "is_admin", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
            or "ADMIN" in role_str
            or "SUPER" in role_str
            or role_str in ("ADMIN", "SUPER_ADMIN", "SUPERADMIN", "SUPERUSER", "PLATFORM_ADMIN", "STAFF")
        )

    def get_object(self, banner_id):
        if str(banner_id).isdigit():
            banner = BannerCampaign.objects.select_related("user").filter(pk=int(banner_id)).first()
            if banner:
                return banner
        return BannerCampaign.objects.select_related("user").filter(property_requests__request_id__iexact=str(banner_id)).first()

    def get(self, request, banner_id):
        banner = self.get_object(banner_id)
        if not banner:
            return Response({"detail": "Banner not found."}, status=status.HTTP_404_NOT_FOUND)
        user = request.user if (request.user and request.user.is_authenticated) else None
        if user and (self._is_admin(user) or check_is_own_banner(banner, request)):
            return Response(AdminBannerCampaignSerializer(banner, context={"request": request}).data)
        return Response(PublicBannerDetailSerializer(banner, context={"request": request}).data)

    def put(self, request, banner_id):
        if not self._is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        banner = self.get_object(banner_id)
        if not banner:
            return Response({"detail": "Banner not found."}, status=status.HTTP_404_NOT_FOUND)

        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        for key in ("image", "bannerImage", "banner_image"):
            if key in request.FILES:
                data["banner_image"] = request.FILES[key]
                break

        serializer = AdminBannerCampaignSerializer(banner, data=data, partial=True, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            from ContentManagement.queue_services import sync_and_promote_banner_queue
            sync_and_promote_banner_queue(placement=banner.placement, city=banner.target_city)
            banner.refresh_from_db()
            return Response(AdminBannerCampaignSerializer(banner, context={"request": request}).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, banner_id):
        return self.put(request, banner_id)

    def delete(self, request, banner_id):
        if not self._is_admin(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        banner = self.get_object(banner_id)
        if not banner:
            return Response({"detail": "Banner not found."}, status=status.HTTP_404_NOT_FOUND)
        placement = banner.placement
        city = banner.target_city
        banner.delete()
        from ContentManagement.queue_services import sync_and_promote_banner_queue
        sync_and_promote_banner_queue(placement=placement, city=city)
        return Response({"message": "Banner campaign deleted successfully."}, status=status.HTTP_200_OK)


class AdminBannerImageUploadView(APIView):
    """
    POST /api/content/admin/banners/<id>/upload-image/
    Dedicated endpoint to upload or replace the banner image only.
    Send as multipart/form-data with key: 'image', 'bannerImage', or 'banner_image'.
    Returns: { banner_image_url, id, message }
    """
    permission_classes = [IsPlatformAdmin]

    def post(self, request, banner_id):
        banner = BannerCampaign.objects.filter(pk=banner_id).first()
        if not banner:
            return Response({"detail": "Banner not found."}, status=status.HTTP_404_NOT_FOUND)

        image_file = (
            request.FILES.get("image")
            or request.FILES.get("bannerImage")
            or request.FILES.get("banner_image")
        )
        if not image_file:
            return Response(
                {"detail": "No image file provided. Use key: image, bannerImage, or banner_image."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        banner.banner_image = image_file
        banner.save(update_fields=["banner_image"])

        image_url = request.build_absolute_uri(banner.banner_image.url) if banner.banner_image else None
        return Response({
            "message": "Banner image uploaded successfully.",
            "banner_image_url": image_url,
            "id": banner.pk,
        }, status=status.HTTP_200_OK)


class AdminBannerSlotsConfigView(APIView):
    """
    GET   /api/content/admin/banners/slots/ — Get current banner slot capacity, occupancy, and allowed limits.
    PATCH /api/content/admin/banners/slots/ — Update maximum active banner slots with restriction enforcement.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        from .queue_services import get_banner_capacity_status
        cap = get_banner_capacity_status()
        return Response({
            "success": True,
            "banner_capacity": cap,
            "bannerCapacity": cap,
            "max_banner_slots": cap["max_slots"],
            "maxBannerSlots": cap["max_slots"],
            "occupied_slots": cap["occupied_slots"],
            "occupiedSlots": cap["occupied_slots"],
            "empty_slots": cap["empty_slots"],
            "emptySlots": cap["empty_slots"],
            "min_allowed_slots": cap["min_allowed_slots"],
            "minAllowedSlots": cap["min_allowed_slots"],
            "can_decrease_slots": cap["can_decrease_slots"],
            "canDecreaseSlots": cap["can_decrease_slots"],
            "max_decrease_allowed": cap["max_decrease_allowed"],
            "maxDecreaseAllowed": cap["max_decrease_allowed"],
        })

    def patch(self, request):
        raw_val = request.data.get("max_banner_slots") or request.data.get("maxBannerSlots") or request.data.get("slots")
        if raw_val is None:
            return Response(
                {"detail": "Please provide 'max_banner_slots' or 'maxBannerSlots'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            val = int(raw_val)
        except (ValueError, TypeError):
            return Response({"detail": "Slots value must be a valid integer."}, status=status.HTTP_400_BAD_REQUEST)

        from Listings.models import ListingLifecycleConfig
        from Listings.serializers import ListingLifecycleConfigSerializer
        config = ListingLifecycleConfig.get_config()
        serializer = ListingLifecycleConfigSerializer(config, data={"max_banner_slots": val}, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()

        from .queue_services import get_banner_capacity_status, sync_and_promote_banner_queue
        sync_and_promote_banner_queue()
        cap = get_banner_capacity_status()
        return Response({
            "success": True,
            "message": f"Banner active slots updated successfully to {val}.",
            "banner_capacity": cap,
            "bannerCapacity": cap,
            "max_banner_slots": val,
            "maxBannerSlots": val,
        }, status=status.HTTP_200_OK)

    def put(self, request):
        return self.patch(request)


class BannerCalendarAvailabilityView(APIView):
    """
    GET /api/content/banners/calendar-availability/
    Aliases: /api/content/banners/calendar/, /api/advertise/calendar-availability/
    Returns day-by-day slot availability for a specified month across all 4 user roles.
    Fully booked days (occupied >= max_banner_slots) are marked is_full=True and is_selectable=False.
    Query Params:
      - year (optional, default current year)
      - month (optional, default current month)
      - placement (optional, default HOMEPAGE_HERO)
      - city (optional, e.g. 'Bhubaneswar' or 'All Cities')
      - locality (optional)
      - duration / duration_days (optional, e.g. 30)
      - request_id (optional, excludes user's own existing hold)
    """
    permission_classes = [AllowAny]

    def get(self, request):
        from .queue_services import get_calendar_month_availability, validate_continuous_slot_availability
        today = timezone.localdate()

        try:
            year = int(request.query_params.get("year", today.year))
            month = int(request.query_params.get("month", today.month))
        except (ValueError, TypeError):
            year = today.year
            month = today.month

        placement = request.query_params.get("placement") or BannerPlacement.HOMEPAGE_HERO
        city = request.query_params.get("city")
        locality = request.query_params.get("locality")
        raw_dur = request.query_params.get("duration") or request.query_params.get("duration_days")
        duration_days = None
        if raw_dur:
            try:
                duration_days = max(1, int(raw_dur))
            except (ValueError, TypeError):
                duration_days = None

        request_id = request.query_params.get("request_id") or request.query_params.get("requestId")

        calendar_data = get_calendar_month_availability(
            year=year,
            month=month,
            placement=placement,
            city=city,
            locality=locality,
            duration_days=duration_days,
            exclude_request_id=request_id,
        )

        # If specific start_date check requested
        target_start = request.query_params.get("start_date") or request.query_params.get("startDate")
        if target_start:
            dur = duration_days or 30
            val_res = validate_continuous_slot_availability(
                start_date=target_start,
                duration_days=dur,
                placement=placement,
                city=city,
                locality=locality,
                exclude_request_id=request_id,
            )
            calendar_data["target_selection_validation"] = val_res

        return Response(calendar_data, status=status.HTTP_200_OK)

    def post(self, request):
        """
        POST /api/content/banners/calendar-availability/
        Action: Validates whether a specific start_date and duration_days can be booked.
        Body: { "start_date": "2026-12-01", "duration_days": 30, "city": "Bhubaneswar", "request_id": "PR-..." }
        """
        from .queue_services import validate_continuous_slot_availability
        data = request.data
        start_date = data.get("start_date") or data.get("startDate")
        dur = data.get("duration_days") or data.get("duration") or 30
        placement = data.get("placement") or BannerPlacement.HOMEPAGE_HERO
        city = data.get("city")
        locality = data.get("locality")
        request_id = data.get("request_id") or data.get("requestId")

        try:
            dur = max(1, int(dur))
        except (ValueError, TypeError):
            dur = 30

        result = validate_continuous_slot_availability(
            start_date=start_date,
            duration_days=dur,
            placement=placement,
            city=city,
            locality=locality,
            exclude_request_id=request_id,
        )
        status_code = status.HTTP_200_OK if result.get("is_available") else status.HTTP_400_BAD_REQUEST
        return Response(result, status=status_code)


class BannerCheckoutHoldView(APIView):
    """
    POST   /api/content/banners/checkout-hold/ — Acquire 15-minute checkout lock during payment.
    DELETE /api/content/banners/checkout-hold/ — Release temporary checkout lock.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .queue_services import acquire_slot_checkout_hold
        data = request.data
        req_id = data.get("request_id") or data.get("requestId")
        if not req_id:
            return Response({"detail": "request_id is required to acquire checkout hold."}, status=status.HTTP_400_BAD_REQUEST)

        start_date = data.get("start_date") or data.get("startDate") or data.get("publication_date")
        duration = data.get("duration_days") or data.get("duration") or 30
        placement = data.get("placement") or BannerPlacement.HOMEPAGE_HERO
        city = data.get("city")
        locality = data.get("locality")

        res = acquire_slot_checkout_hold(
            request_id=req_id,
            user_id=request.user.pk,
            start_date=start_date,
            duration_days=duration,
            placement=placement,
            city=city,
            locality=locality,
        )
        if not res.get("success"):
            return Response(res, status=status.HTTP_409_CONFLICT)
        return Response(res, status=status.HTTP_200_OK)

    def delete(self, request):
        from .queue_services import release_slot_checkout_hold
        req_id = request.data.get("request_id") or request.query_params.get("request_id")
        if not req_id:
            return Response({"detail": "request_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        released = release_slot_checkout_hold(req_id)
        return Response({"success": True, "released": released, "request_id": req_id}, status=status.HTTP_200_OK)


def _send_email_async(subject, message, from_email, recipient_list):
    """Send email in a background daemon thread so SMTP latency never blocks HTTP responses."""
    if not recipient_list:
        return
    import threading
    from django.core.mail import send_mail

    def _task():
        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=from_email,
                recipient_list=recipient_list,
                fail_silently=True,
            )
        except Exception:
            pass

    threading.Thread(target=_task, daemon=True).start()


from rest_framework.throttling import AnonRateThrottle


class ContactUsAnonThrottle(AnonRateThrottle):
    rate = "20/hour"


class ContactUsSubmitView(APIView):
    """
    POST /api/contact-us/
    POST /api/content/contact-us/
    Buyer/visitor Contact Us form submission (name, mobile, email, message).
    Auto-populates name/mobile/email from request.user if authenticated and omitted.
    Validates email & phone format, enforces IP & mobile/email rate limits, and notifies admins + buyer.
    """
    permission_classes = [AllowAny]
    throttle_classes = [ContactUsAnonThrottle]

    def post(self, request):
        data = request.data
        buyer_user = request.user if (request.user and request.user.is_authenticated) else None

        name = (data.get("name") or (getattr(buyer_user, "name", "") if buyer_user else "") or "").strip()
        mobile = (
            data.get("mobile")
            or data.get("mobile_number")
            or data.get("phone")
            or (getattr(buyer_user, "mobile_number", "") if buyer_user else "")
            or ""
        ).strip()
        email = (data.get("email") or data.get("email_id") or (getattr(buyer_user, "email", "") if buyer_user else "") or "").strip()
        message = (data.get("message") or "").strip()

        serializer = ContactUsCreateSerializer(
            data={"name": name, "mobile": mobile, "email": email, "message": message}
        )
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        # Duplicate & rate-limit guards
        from datetime import timedelta
        dup_cutoff = timezone.now() - timedelta(minutes=10)
        if ContactUsSubmission.objects.filter(
            mobile=validated["mobile"],
            message=validated["message"],
            created_at__gte=dup_cutoff,
        ).exists():
            return Response(
                {"detail": "Your message was already submitted recently. Our team will get back to you shortly."},
                status=status.HTTP_409_CONFLICT,
            )

        rate_cutoff = timezone.now() - timedelta(hours=1)
        recent_count = ContactUsSubmission.objects.filter(
            created_at__gte=rate_cutoff,
        ).filter(Q(mobile=validated["mobile"]) | Q(email__iexact=validated["email"])).count()
        if recent_count >= 5:
            return Response(
                {"detail": "Too many contact requests submitted. Please try again later."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        if not buyer_user:
            from LoginAccess.models import Admin
            short_mob = validated["mobile"][-10:] if len(validated["mobile"]) >= 10 else validated["mobile"]
            buyer_user = Admin.objects.filter(
                Q(mobile_number__endswith=short_mob) | Q(email__iexact=validated["email"])
            ).first()

        submission = ContactUsSubmission.objects.create(
            user=buyer_user,
            name=validated["name"],
            mobile=validated["mobile"],
            email=validated["email"],
            message=validated["message"],
            status=ContactUsStatus.NEW,
        )

        # Notify all active platform admins (In-App + Email)
        try:
            from LoginAccess.models import Admin, InAppNotification, NotificationType
            admins = list(Admin.objects.filter(Q(role="ADMIN") | Q(is_admin=True), is_active=True))
            notif_msg = (
                f"New Contact Us message from {submission.name} "
                f"(Phone: {submission.mobile}, Email: {submission.email}): \"{submission.message[:120]}\""
            )
            admin_emails = []
            for admin_user in admins:
                InAppNotification.send_notification(
                    recipient=admin_user,
                    title="New Contact Us Message 📩",
                    message=notif_msg,
                    notification_type=NotificationType.LEAD,
                    action_url="/admin/contact-us",
                )
                if getattr(admin_user, "email", None):
                    admin_emails.append(admin_user.email)

            from django.conf import settings as django_settings
            from_email = getattr(django_settings, "DEFAULT_FROM_EMAIL", "noreply@citynest.in")

            if admin_emails:
                _send_email_async(
                    subject=f"[CityNest Contact Us] New message from {submission.name}",
                    message=(
                        f"New Contact Us submission (#{submission.id}):\n\n"
                        f"Name: {submission.name}\n"
                        f"Phone: {submission.mobile}\n"
                        f"Email: {submission.email}\n"
                        f"Message: {submission.message}\n"
                    ),
                    from_email=from_email,
                    recipient_list=admin_emails,
                )

            # Buyer acknowledgment email
            _send_email_async(
                subject="We received your message — CityNest Support",
                message=(
                    f"Hi {submission.name},\n\n"
                    f"Thank you for contacting CityNest. We have received your message (Ticket #{submission.id}) "
                    f"and our team will get back to you shortly.\n\n"
                    f"Your message:\n{submission.message}\n"
                ),
                from_email=from_email,
                recipient_list=[submission.email],
            )
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Failed to dispatch Contact Us notifications: %s", e)

        return Response(
            {
                "success": True,
                "message": "Thank you for contacting us. Our team will reach out to you shortly.",
                "data": ContactUsCreateSerializer(submission).data,
            },
            status=status.HTTP_201_CREATED,
        )


class BuyerContactUsHistoryView(APIView):
    """
    GET /api/contact-us/history/
    GET /api/content/contact-us/history/
    Returns the authenticated buyer's Contact Us submission history and live status updates.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        match_q = Q(user=user)
        if getattr(user, "mobile_number", None):
            short_mob = user.mobile_number[-10:] if len(user.mobile_number) >= 10 else user.mobile_number
            match_q |= Q(mobile__endswith=short_mob)
        if getattr(user, "email", None):
            match_q |= Q(email__iexact=user.email)

        qs = ContactUsSubmission.objects.filter(match_q)

        status_filter = request.query_params.get("status", "").strip().lower()
        if status_filter and status_filter != "all":
            qs = qs.filter(status=status_filter)

        from django.core.paginator import Paginator
        try:
            page_num = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page_num = 1
        try:
            page_size = min(100, max(1, int(request.query_params.get("page_size", 20))))
        except (TypeError, ValueError):
            page_size = 20

        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_num)

        return Response(
            {
                "count": paginator.count,
                "page": page_obj.number,
                "page_size": page_size,
                "total_pages": paginator.num_pages,
                "results": BuyerContactUsHistorySerializer(page_obj.object_list, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


def _notify_buyer_contact_us_update(submission, prev_status, prev_reply):
    """Notify the buyer (In-App + Email) when admin updates status or adds a reply."""
    status_changed = submission.status != prev_status
    reply_added = bool(submission.admin_reply and submission.admin_reply != prev_reply)
    if not (status_changed or reply_added):
        return

    status_label = submission.get_status_display()
    if submission.status == ContactUsStatus.RESOLVED:
        title = "Contact Us Request Resolved ✅"
    elif reply_added:
        title = "New Reply on Your Contact Us Request 💬"
    else:
        title = f"Contact Us Status Updated: {status_label}"

    msg_parts = [f"Your Contact Us request (#{submission.id}) status is now '{status_label}'."]
    if submission.admin_reply:
        msg_parts.append(f"Admin reply: \"{submission.admin_reply[:160]}\"")
    notif_msg = " ".join(msg_parts)

    try:
        recipient = submission.user
        if not recipient:
            from LoginAccess.models import Admin
            short_mob = submission.mobile[-10:] if len(submission.mobile) >= 10 else submission.mobile
            recipient = Admin.objects.filter(
                Q(mobile_number__endswith=short_mob) | Q(email__iexact=submission.email)
            ).first()

        if recipient:
            from LoginAccess.models import InAppNotification, NotificationType
            InAppNotification.send_notification(
                recipient=recipient,
                title=title,
                message=notif_msg,
                notification_type=NotificationType.LEAD,
                action_url="/contact-us/history",
            )

        if submission.email:
            from django.conf import settings as django_settings
            _send_email_async(
                subject=f"[CityNest] {title} (Ticket #{submission.id})",
                message=(
                    f"Hi {submission.name},\n\n"
                    f"Your Contact Us request (#{submission.id}) has been updated.\n"
                    f"Status: {status_label}\n"
                    + (f"\nReply from CityNest Team:\n{submission.admin_reply}\n" if submission.admin_reply else "")
                    + "\nYou can view your full request history in your CityNest account."
                ),
                from_email=getattr(django_settings, "DEFAULT_FROM_EMAIL", "noreply@citynest.in"),
                recipient_list=[submission.email],
            )
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Failed to notify buyer on Contact Us update: %s", e)


class AdminContactUsListView(APIView):
    """
    GET /api/admin/contact-us/
    GET /api/content/admin/contact-us/
    Admin endpoint to list Contact Us submissions with ?status=, ?search=, and ?page=/?page_size= pagination.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = ContactUsSubmission.objects.select_related("user", "assigned_to").all()

        status_filter = request.query_params.get("status", "").strip().lower()
        if status_filter and status_filter != "all":
            qs = qs.filter(status=status_filter)

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(mobile__icontains=search)
                | Q(email__icontains=search)
                | Q(message__icontains=search)
            )

        all_qs = ContactUsSubmission.objects.all()
        summary = {
            "total": all_qs.count(),
            "new": all_qs.filter(status=ContactUsStatus.NEW).count(),
            "in_progress": all_qs.filter(status=ContactUsStatus.IN_PROGRESS).count(),
            "resolved": all_qs.filter(status=ContactUsStatus.RESOLVED).count(),
            "closed": all_qs.filter(status=ContactUsStatus.CLOSED).count(),
        }

        from django.core.paginator import Paginator
        try:
            page_num = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page_num = 1
        try:
            page_size = min(100, max(1, int(request.query_params.get("page_size", 20))))
        except (TypeError, ValueError):
            page_size = 20

        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_num)

        serializer = AdminContactUsSerializer(page_obj.object_list, many=True)
        return Response(
            {
                "count": paginator.count,
                "page": page_obj.number,
                "page_size": page_size,
                "total_pages": paginator.num_pages,
                "summary": summary,
                "results": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class AdminContactUsDetailView(APIView):
    """
    GET/PATCH/DELETE /api/admin/contact-us/<int:pk>/
    GET/PATCH/DELETE /api/content/admin/contact-us/<int:pk>/
    Admin endpoint to view, assign, reply, resolve, or delete a Contact Us submission.
    """
    permission_classes = [IsPlatformAdmin]

    def _get_object(self, pk):
        return ContactUsSubmission.objects.select_related("user", "assigned_to").filter(pk=pk).first()

    def get(self, request, pk):
        obj = self._get_object(pk)
        if not obj:
            return Response({"detail": "Contact Us submission not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminContactUsSerializer(obj).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self._get_object(pk)
        if not obj:
            return Response({"detail": "Contact Us submission not found."}, status=status.HTTP_404_NOT_FOUND)
        prev_status = obj.status
        prev_reply = obj.admin_reply

        serializer = AdminContactUsSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()

        if updated.status == ContactUsStatus.RESOLVED and not updated.resolved_at:
            updated.resolved_at = timezone.now()
            updated.save(update_fields=["resolved_at"])

        _notify_buyer_contact_us_update(updated, prev_status, prev_reply)
        return Response(AdminContactUsSerializer(updated).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        obj = self._get_object(pk)
        if not obj:
            return Response({"detail": "Contact Us submission not found."}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"success": True, "detail": "Submission deleted."}, status=status.HTTP_200_OK)


class AdminContactUsResolveView(APIView):
    """
    POST /api/admin/contact-us/<int:pk>/resolve/
    POST /api/content/admin/contact-us/<int:pk>/resolve/
    Dedicated endpoint for admin to mark a Contact Us submission as resolved (with optional admin_reply/admin_notes).
    """
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        obj = ContactUsSubmission.objects.select_related("user", "assigned_to").filter(pk=pk).first()
        if not obj:
            return Response({"detail": "Contact Us submission not found."}, status=status.HTTP_404_NOT_FOUND)

        prev_status = obj.status
        prev_reply = obj.admin_reply

        obj.status = ContactUsStatus.RESOLVED
        if not obj.resolved_at:
            obj.resolved_at = timezone.now()
        if not obj.assigned_to:
            obj.assigned_to = request.user
        if "admin_reply" in request.data or "reply" in request.data:
            obj.admin_reply = (request.data.get("admin_reply") or request.data.get("reply") or "").strip()
        if "admin_notes" in request.data:
            obj.admin_notes = (request.data.get("admin_notes") or "").strip()
        obj.save()

        _notify_buyer_contact_us_update(obj, prev_status, prev_reply)
        return Response(
            {
                "success": True,
                "message": "Contact Us submission marked as resolved.",
                "data": AdminContactUsSerializer(obj).data,
            },
            status=status.HTTP_200_OK,
        )


class BuyerContactUsReopenView(APIView):
    """
    POST /api/contact-us/<int:pk>/reopen/
    POST /api/content/contact-us/<int:pk>/reopen/
    Allows an authenticated buyer to reopen a resolved/closed Contact Us ticket with an optional follow-up message.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        user = request.user
        match_q = Q(user=user)
        if getattr(user, "mobile_number", None):
            short_mob = user.mobile_number[-10:] if len(user.mobile_number) >= 10 else user.mobile_number
            match_q |= Q(mobile__endswith=short_mob)
        if getattr(user, "email", None):
            match_q |= Q(email__iexact=user.email)

        obj = ContactUsSubmission.objects.filter(pk=pk).filter(match_q).first()
        if not obj:
            return Response({"detail": "Contact Us submission not found."}, status=status.HTTP_404_NOT_FOUND)

        if obj.status not in (ContactUsStatus.RESOLVED, ContactUsStatus.CLOSED):
            return Response(
                {"detail": "Only resolved or closed requests can be reopened."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        follow_up = (request.data.get("message") or "").strip()
        if follow_up:
            obj.message = f"{obj.message}\n\n[Follow-up]: {follow_up}"
        obj.status = ContactUsStatus.IN_PROGRESS
        obj.resolved_at = None
        obj.save()

        # Notify admins
        try:
            from LoginAccess.models import Admin, InAppNotification, NotificationType
            admins = Admin.objects.filter(Q(role="ADMIN") | Q(is_admin=True), is_active=True)
            notif_msg = f"Ticket #{obj.id} was reopened by {obj.name} ({obj.mobile})."
            if follow_up:
                notif_msg += f" Follow-up: \"{follow_up[:120]}\""
            for admin_user in admins:
                InAppNotification.send_notification(
                    recipient=admin_user,
                    title="Contact Us Request Reopened 🔄",
                    message=notif_msg,
                    notification_type=NotificationType.LEAD,
                    action_url="/admin/contact-us",
                )
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Failed to notify admins on Contact Us reopen: %s", e)

        return Response(
            {
                "success": True,
                "message": "Your Contact Us request has been reopened.",
                "data": BuyerContactUsHistorySerializer(obj).data,
            },
            status=status.HTTP_200_OK,
        )


class BannerCallbackRequestCreateView(APIView):
    """
    POST /api/content/ads/<int:banner_id>/request-callback/
    POST /api/content/banners/<int:banner_id>/request-callback/
    POST /api/ads/<int:banner_id>/request-callback/
    Dedicated endpoint for Advertise With Us callback requests (stored in AdCallbackRequest,
    completely separate from Property Enquiry and PropertyChat).
    """
    permission_classes = [AllowAny]

    def post(self, request, banner_id=None):
        banner = None
        if banner_id is not None:
            if str(banner_id).isdigit():
                banner = BannerCampaign.objects.select_related("user").filter(pk=int(banner_id)).first()
            if not banner:
                banner = BannerCampaign.objects.select_related("user").filter(
                    property_requests__request_id__iexact=str(banner_id)
                ).first()

        if not banner:
            return Response({"detail": "Advertisement banner not found."}, status=status.HTTP_404_NOT_FOUND)

        if not banner.is_active or (banner.end_date and banner.end_date < timezone.localdate()):
            return Response(
                {"detail": "This advertisement has expired or is no longer active."},
                status=status.HTTP_410_GONE,
            )

        data = request.data
        buyer_user = request.user if (request.user and request.user.is_authenticated) else None

        name = (data.get("name") or (getattr(buyer_user, "name", "") if buyer_user else "") or "").strip()
        mobile = (
            data.get("mobile")
            or data.get("mobile_number")
            or data.get("phone")
            or (getattr(buyer_user, "mobile_number", "") if buyer_user else "")
            or ""
        ).strip()
        email = (data.get("email") or data.get("email_id") or (getattr(buyer_user, "email", "") if buyer_user else "") or "").strip()
        message = (
            data.get("message")
            or f"Hi, please call me back regarding your advertisement '{banner.title}'."
        ).strip()

        serializer = AdCallbackCreateSerializer(
            data={"name": name, "mobile": mobile, "email": email, "message": message}
        )
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        # 24-hour duplicate guard per banner + mobile/buyer
        from datetime import timedelta
        cooldown_cutoff = timezone.now() - timedelta(hours=24)
        dup_q = Q(mobile=validated["mobile"])
        if buyer_user:
            dup_q |= Q(buyer=buyer_user)
        if AdCallbackRequest.objects.filter(
            banner=banner,
            created_at__gte=cooldown_cutoff,
        ).filter(dup_q).exists():
            return Response(
                {"detail": "You have already requested a callback for this advertisement recently. The advertiser will contact you shortly."},
                status=status.HTTP_409_CONFLICT,
            )

        if not buyer_user:
            from LoginAccess.models import Admin
            short_mob = validated["mobile"][-10:] if len(validated["mobile"]) >= 10 else validated["mobile"]
            buyer_user = Admin.objects.filter(
                Q(mobile_number__endswith=short_mob) | Q(email__iexact=validated["email"])
            ).first()

        advertiser_user = banner.user
        if not advertiser_user:
            req = banner.property_requests.first()
            if req and req.user:
                advertiser_user = req.user

        BannerCampaign.objects.filter(pk=banner.pk).update(clicks_count=F("clicks_count") + 1)

        callback_req = AdCallbackRequest.objects.create(
            banner=banner,
            advertiser=advertiser_user,
            buyer=buyer_user,
            name=validated["name"],
            mobile=validated["mobile"],
            email=validated["email"],
            message=validated["message"],
            status=AdCallbackStatus.NEW,
        )

        # In-App Notification to advertiser
        if advertiser_user:
            try:
                from LoginAccess.models import InAppNotification, NotificationType
                notif_msg = (
                    f"New callback request for your ad '{banner.title}' from {callback_req.name} "
                    f"(Phone: {callback_req.mobile}, Email: {callback_req.email}): \"{callback_req.message[:120]}\""
                )
                InAppNotification.send_notification(
                    recipient=advertiser_user,
                    title="New Callback Request! 📞",
                    message=notif_msg,
                    notification_type=NotificationType.LEAD,
                    action_url="/advertise/callbacks",
                )
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning("Failed to dispatch in-app notification for ad callback: %s", e)

        # Async email alert to advertiser
        advertiser_email_addr = (
            getattr(banner, "advertiser_email", None)
            or (getattr(advertiser_user, "email", None) if advertiser_user else None)
        )
        if advertiser_email_addr:
            from django.conf import settings as django_settings
            _send_email_async(
                subject=f"Callback Request for your ad: {banner.title}",
                message=(
                    f"Hello {banner.advertiser_name or (advertiser_user.name if advertiser_user else 'Advertiser')},\n\n"
                    f"You have received a new callback request for your advertisement '{banner.title}'.\n\n"
                    f"Buyer Name: {callback_req.name}\n"
                    f"Phone: {callback_req.mobile}\n"
                    f"Email: {callback_req.email}\n"
                    f"Message: {callback_req.message}\n\n"
                    f"Please log in to your CityNest dashboard to respond."
                ),
                from_email=getattr(django_settings, "DEFAULT_FROM_EMAIL", "noreply@citynest.in"),
                recipient_list=[advertiser_email_addr],
            )

        return Response(
            {
                "success": True,
                "message": "Callback request submitted successfully. The advertiser has been notified.",
                "callback_id": callback_req.id,
                "data": AdCallbackCreateSerializer(callback_req).data,
                "advertiser": {
                    "name": banner.advertiser_name,
                    "phone": banner.advertiser_phone,
                    "email": banner.advertiser_email,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class AdvertiserAdCallbackListView(APIView):
    """
    GET /api/content/advertise/callbacks/
    GET /api/advertise/callbacks/
    Separate endpoint for advertisers to view callback requests for their advertisements.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        qs = AdCallbackRequest.objects.select_related("banner", "advertiser", "buyer").filter(
            Q(advertiser=user) | Q(banner__user=user) | Q(banner__property_requests__user=user)
        ).distinct()

        banner_id = request.query_params.get("banner_id")
        if banner_id and str(banner_id).isdigit():
            qs = qs.filter(banner_id=int(banner_id))

        status_filter = request.query_params.get("status", "").strip().lower()
        if status_filter and status_filter != "all":
            qs = qs.filter(status=status_filter)

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(mobile__icontains=search)
                | Q(email__icontains=search)
                | Q(message__icontains=search)
                | Q(banner__title__icontains=search)
            )

        summary = {
            "total": qs.count(),
            "new": qs.filter(status=AdCallbackStatus.NEW).count(),
            "contacted": qs.filter(status=AdCallbackStatus.CONTACTED).count(),
            "resolved": qs.filter(status=AdCallbackStatus.RESOLVED).count(),
            "closed": qs.filter(status=AdCallbackStatus.CLOSED).count(),
        }

        from django.core.paginator import Paginator
        try:
            page_num = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page_num = 1
        try:
            page_size = min(100, max(1, int(request.query_params.get("page_size", 20))))
        except (TypeError, ValueError):
            page_size = 20

        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_num)

        return Response(
            {
                "count": paginator.count,
                "page": page_obj.number,
                "page_size": page_size,
                "total_pages": paginator.num_pages,
                "summary": summary,
                "results": AdCallbackRequestSerializer(page_obj.object_list, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


# ==============================================================================
# Terms & Conditions (Admin CRUD + Toggle Status + Public Active List)
# ==============================================================================


class AdminTermsAndConditionListCreateView(APIView):
    """
    GET  /api/admin/terms-and-conditions/ — List all Terms & Conditions with search/status filters & KPIs.
    POST /api/admin/terms-and-conditions/ — Create a new Terms & Conditions entry.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = TermsAndCondition.objects.all()

        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(heading__icontains=search)
                | Q(description__icontains=search)
            )

        is_active_param = request.query_params.get("is_active")
        status_param = request.query_params.get("status")
        if is_active_param is not None and is_active_param != "":
            qs = qs.filter(is_active=is_active_param.strip().lower() in ("true", "1", "yes"))
        elif status_param and status_param.strip().lower() != "all":
            normalized = status_param.strip().lower()
            if normalized == "active":
                qs = qs.filter(is_active=True)
            elif normalized == "inactive":
                qs = qs.filter(is_active=False)

        all_terms = TermsAndCondition.objects.all()
        total_count = all_terms.count()
        active_count = all_terms.filter(is_active=True).count()
        summary = {
            "total_count": total_count,
            "active_count": active_count,
            "inactive_count": total_count - active_count,
        }

        serializer = AdminTermsAndConditionSerializer(qs, many=True)
        return Response({
            "summary": summary,
            "count": qs.count(),
            "results": serializer.data,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = AdminTermsAndConditionSerializer(data=request.data)
        if serializer.is_valid():
            term = serializer.save()
            return Response(
                AdminTermsAndConditionSerializer(term).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AdminTermsAndConditionDetailView(APIView):
    """
    GET/PUT/PATCH/DELETE /api/admin/terms-and-conditions/<id>/
    View, edit, or delete a single Terms & Conditions entry.
    """
    permission_classes = [IsPlatformAdmin]

    def get_object(self, pk):
        return TermsAndCondition.objects.filter(pk=pk).first()

    def get(self, request, pk):
        term = self.get_object(pk)
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminTermsAndConditionSerializer(term).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk, partial):
        term = self.get_object(pk)
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = AdminTermsAndConditionSerializer(term, data=request.data, partial=partial)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        term = self.get_object(pk)
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)
        deleted_id = term.id
        term.delete()
        return Response({
            "success": True,
            "message": "Terms and condition deleted successfully.",
            "deleted_id": deleted_id,
        }, status=status.HTTP_200_OK)


class AdminTermsAndConditionToggleStatusView(APIView):
    """
    POST/PATCH /api/admin/terms-and-conditions/<id>/toggle-status/
    Toggle active/inactive status (or set explicitly if `is_active` is supplied).
    """
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        return self._toggle(request, pk)

    def patch(self, request, pk):
        return self._toggle(request, pk)

    def _toggle(self, request, pk):
        term = TermsAndCondition.objects.filter(pk=pk).first()
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)

        if "is_active" in request.data or "isActive" in request.data:
            raw_val = request.data.get("is_active", request.data.get("isActive"))
            if isinstance(raw_val, bool):
                term.is_active = raw_val
            elif isinstance(raw_val, str):
                term.is_active = raw_val.strip().lower() in ("true", "1", "yes", "active")
            else:
                term.is_active = bool(raw_val)
        else:
            term.is_active = not term.is_active

        term.save(update_fields=["is_active", "updated_at"])
        return Response({
            "message": f"Status updated to {'active' if term.is_active else 'inactive'}.",
            "is_active": term.is_active,
            "data": AdminTermsAndConditionSerializer(term).data,
        }, status=status.HTTP_200_OK)


class PublicTermsAndConditionListView(APIView):
    """
    GET /api/terms-and-conditions/
    Public endpoint returning only active Terms & Conditions for user acceptance flows.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = TermsAndCondition.objects.filter(is_active=True)
        serializer = PublicTermsAndConditionSerializer(qs, many=True)
        return Response({
            "count": qs.count(),
            "results": serializer.data,
        }, status=status.HTTP_200_OK)


class AdvertiserAdCallbackDetailView(APIView):
    """
    GET/PATCH/PUT /api/content/advertise/callbacks/<int:pk>/
    GET/PATCH/PUT /api/advertise/callbacks/<int:pk>/
    Allows the advertiser (or admin) to view or update status/advertiser_notes on an ad callback request.
    """
    permission_classes = [IsAuthenticated]

    def _get_object(self, request, pk):
        user = request.user
        role_str = str(getattr(user, "role", "")).upper()
        is_admin = bool(getattr(user, "is_admin", False) or role_str == "ADMIN")
        qs = AdCallbackRequest.objects.select_related("banner", "advertiser", "buyer").filter(pk=pk)
        if not is_admin:
            qs = qs.filter(
                Q(advertiser=user) | Q(banner__user=user) | Q(banner__property_requests__user=user)
            ).distinct()
        return qs.first()

    def get(self, request, pk):
        obj = self._get_object(request, pk)
        if not obj:
            return Response({"detail": "Callback request not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdCallbackRequestSerializer(obj).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self._get_object(request, pk)
        if not obj:
            return Response({"detail": "Callback request not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = AdCallbackRequestSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self.patch(request, pk)


class AdminAdCallbackListView(APIView):
    """
    GET /api/content/admin/ad-callbacks/
    GET /api/admin/ad-callbacks/
    Admin endpoint to view all Advertise With Us callback requests (separate from Property Enquiries).
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = AdCallbackRequest.objects.select_related("banner", "advertiser", "buyer").all()

        banner_id = request.query_params.get("banner_id")
        if banner_id and str(banner_id).isdigit():
            qs = qs.filter(banner_id=int(banner_id))

        advertiser_id = request.query_params.get("advertiser_id")
        if advertiser_id:
            qs = qs.filter(Q(advertiser__user_id=advertiser_id) | Q(banner__user__user_id=advertiser_id))

        status_filter = request.query_params.get("status", "").strip().lower()
        if status_filter and status_filter != "all":
            qs = qs.filter(status=status_filter)

        search = request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(mobile__icontains=search)
                | Q(email__icontains=search)
                | Q(message__icontains=search)
                | Q(banner__title__icontains=search)
            )

        summary = {
            "total": qs.count(),
            "new": qs.filter(status=AdCallbackStatus.NEW).count(),
            "contacted": qs.filter(status=AdCallbackStatus.CONTACTED).count(),
            "resolved": qs.filter(status=AdCallbackStatus.RESOLVED).count(),
            "closed": qs.filter(status=AdCallbackStatus.CLOSED).count(),
        }

        from django.core.paginator import Paginator
        try:
            page_num = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page_num = 1
        try:
            page_size = min(100, max(1, int(request.query_params.get("page_size", 20))))
        except (TypeError, ValueError):
            page_size = 20

        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_num)

        return Response(
            {
                "count": paginator.count,
                "page": page_obj.number,
                "page_size": page_size,
                "total_pages": paginator.num_pages,
                "summary": summary,
                "results": AdCallbackRequestSerializer(page_obj.object_list, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


# ==============================================================================
# Terms & Conditions (Admin CRUD + Toggle Status + Public Active List)
# ==============================================================================


class AdminTermsAndConditionListCreateView(APIView):
    """
    GET  /api/admin/terms-and-conditions/ — List all Terms & Conditions with search/status filters & KPIs.
    POST /api/admin/terms-and-conditions/ — Create a new Terms & Conditions entry.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = TermsAndCondition.objects.all()

        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(heading__icontains=search)
                | Q(description__icontains=search)
            )

        is_active_param = request.query_params.get("is_active")
        status_param = request.query_params.get("status")
        if is_active_param is not None and is_active_param != "":
            qs = qs.filter(is_active=is_active_param.strip().lower() in ("true", "1", "yes"))
        elif status_param and status_param.strip().lower() != "all":
            normalized = status_param.strip().lower()
            if normalized == "active":
                qs = qs.filter(is_active=True)
            elif normalized == "inactive":
                qs = qs.filter(is_active=False)

        all_terms = TermsAndCondition.objects.all()
        total_count = all_terms.count()
        active_count = all_terms.filter(is_active=True).count()
        summary = {
            "total_count": total_count,
            "active_count": active_count,
            "inactive_count": total_count - active_count,
        }

        serializer = AdminTermsAndConditionSerializer(qs, many=True)
        return Response({
            "summary": summary,
            "count": qs.count(),
            "results": serializer.data,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = AdminTermsAndConditionSerializer(data=request.data)
        if serializer.is_valid():
            term = serializer.save()
            return Response(
                AdminTermsAndConditionSerializer(term).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AdminTermsAndConditionDetailView(APIView):
    """
    GET/PUT/PATCH/DELETE /api/admin/terms-and-conditions/<id>/
    View, edit, or delete a single Terms & Conditions entry.
    """
    permission_classes = [IsPlatformAdmin]

    def get_object(self, pk):
        return TermsAndCondition.objects.filter(pk=pk).first()

    def get(self, request, pk):
        term = self.get_object(pk)
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminTermsAndConditionSerializer(term).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk, partial):
        term = self.get_object(pk)
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = AdminTermsAndConditionSerializer(term, data=request.data, partial=partial)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        term = self.get_object(pk)
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)
        deleted_id = term.id
        term.delete()
        return Response({
            "success": True,
            "message": "Terms and condition deleted successfully.",
            "deleted_id": deleted_id,
        }, status=status.HTTP_200_OK)


class AdminTermsAndConditionToggleStatusView(APIView):
    """
    POST/PATCH /api/admin/terms-and-conditions/<id>/toggle-status/
    Toggle active/inactive status (or set explicitly if `is_active` is supplied).
    """
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        return self._toggle(request, pk)

    def patch(self, request, pk):
        return self._toggle(request, pk)

    def _toggle(self, request, pk):
        term = TermsAndCondition.objects.filter(pk=pk).first()
        if not term:
            return Response({"detail": "Terms and condition not found."}, status=status.HTTP_404_NOT_FOUND)

        if "is_active" in request.data or "isActive" in request.data:
            raw_val = request.data.get("is_active", request.data.get("isActive"))
            if isinstance(raw_val, bool):
                term.is_active = raw_val
            elif isinstance(raw_val, str):
                term.is_active = raw_val.strip().lower() in ("true", "1", "yes", "active")
            else:
                term.is_active = bool(raw_val)
        else:
            term.is_active = not term.is_active

        term.save(update_fields=["is_active", "updated_at"])
        return Response({
            "message": f"Status updated to {'active' if term.is_active else 'inactive'}.",
            "is_active": term.is_active,
            "data": AdminTermsAndConditionSerializer(term).data,
        }, status=status.HTTP_200_OK)


class PublicTermsAndConditionListView(APIView):
    """
    GET /api/terms-and-conditions/
    Public endpoint returning only active Terms & Conditions for user acceptance flows.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = TermsAndCondition.objects.filter(is_active=True)
        serializer = PublicTermsAndConditionSerializer(qs, many=True)
        return Response({
            "count": qs.count(),
            "results": serializer.data,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# PROPERTY GUIDANCE (Admin CRUD + Toggle Status + Public Active List)
# ==============================================================================


class AdminPropertyGuidanceListCreateView(APIView):
    """
    GET  /api/content/admin/property-guidance/ — List all Property Guidance cards with search/status filters & KPIs.
    POST /api/content/admin/property-guidance/ — Create a new Property Guidance card.
    """
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        qs = PropertyGuidance.objects.all()

        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(subtitle__icontains=search)
                | Q(points_heading__icontains=search)
            )

        is_active_param = request.query_params.get("is_active")
        status_param = request.query_params.get("status")
        if is_active_param is not None and is_active_param != "":
            qs = qs.filter(is_active=is_active_param.strip().lower() in ("true", "1", "yes"))
        elif status_param and status_param.strip().lower() != "all":
            normalized = status_param.strip().lower()
            if normalized == "active":
                qs = qs.filter(is_active=True)
            elif normalized == "inactive":
                qs = qs.filter(is_active=False)

        all_guides = PropertyGuidance.objects.all()
        total_count = all_guides.count()
        active_count = all_guides.filter(is_active=True).count()
        summary = {
            "total_count": total_count,
            "active_count": active_count,
            "inactive_count": total_count - active_count,
        }

        serializer = AdminPropertyGuidanceSerializer(qs, many=True)
        return Response({
            "summary": summary,
            "count": qs.count(),
            "results": serializer.data,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = AdminPropertyGuidanceSerializer(data=request.data)
        if serializer.is_valid():
            guide = serializer.save()
            return Response(
                AdminPropertyGuidanceSerializer(guide).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AdminPropertyGuidanceDetailView(APIView):
    """
    GET/PUT/PATCH/DELETE /api/content/admin/property-guidance/<id>/
    View, edit, or delete a single Property Guidance card.
    """
    permission_classes = [IsPlatformAdmin]

    def get_object(self, pk):
        return PropertyGuidance.objects.filter(pk=pk).first()

    def get(self, request, pk):
        guide = self.get_object(pk)
        if not guide:
            return Response({"detail": "Property guidance not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(AdminPropertyGuidanceSerializer(guide).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk, partial):
        guide = self.get_object(pk)
        if not guide:
            return Response({"detail": "Property guidance not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = AdminPropertyGuidanceSerializer(guide, data=request.data, partial=partial)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        guide = self.get_object(pk)
        if not guide:
            return Response({"detail": "Property guidance not found."}, status=status.HTTP_404_NOT_FOUND)
        deleted_id = guide.id
        guide.delete()
        return Response({
            "success": True,
            "message": "Property guidance deleted successfully.",
            "deleted_id": deleted_id,
        }, status=status.HTTP_200_OK)


class AdminPropertyGuidanceToggleStatusView(APIView):
    """
    POST/PATCH /api/content/admin/property-guidance/<id>/toggle-status/
    Toggle active/inactive status (or set explicitly if `is_active` is supplied).
    """
    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        return self._toggle(request, pk)

    def patch(self, request, pk):
        return self._toggle(request, pk)

    def _toggle(self, request, pk):
        guide = PropertyGuidance.objects.filter(pk=pk).first()
        if not guide:
            return Response({"detail": "Property guidance not found."}, status=status.HTTP_404_NOT_FOUND)

        if "is_active" in request.data or "isActive" in request.data:
            raw_val = request.data.get("is_active", request.data.get("isActive"))
            if isinstance(raw_val, bool):
                target_active = raw_val
            elif isinstance(raw_val, str):
                target_active = raw_val.strip().lower() in ("true", "1", "yes", "active")
            else:
                target_active = bool(raw_val)
        else:
            target_active = not guide.is_active

        if target_active and not guide.get_active_points():
            return Response(
                {"points": ["At least one active point is required before activating this guide."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        guide.is_active = target_active
        guide.save(update_fields=["is_active", "updated_at"])
        return Response({
            "message": f"Status updated to {'active' if guide.is_active else 'inactive'}.",
            "is_active": guide.is_active,
            "data": AdminPropertyGuidanceSerializer(guide).data,
        }, status=status.HTTP_200_OK)


class PublicPropertyGuidanceListView(APIView):
    """
    GET /api/content/property-guidance/
    Public endpoint returning only active Property Guidance cards ordered by display_order.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = PropertyGuidance.objects.filter(is_active=True)
        serializer = PublicPropertyGuidanceSerializer(qs, many=True)
        results = []
        for idx, item in enumerate(serializer.data, start=1):
            entry = dict(item)
            entry["guide_number"] = f"{idx:02d}"
            entry["guide_label"] = f"{idx:02d} / GUIDE"
            results.append(entry)
        return Response({
            "count": len(results),
            "results": results,
        }, status=status.HTTP_200_OK)


