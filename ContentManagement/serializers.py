import os
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from .models import (
    BannerCampaign,
    CityMarketOverview,
    HotTopic,
    LocalityPriceTrend,
    NewsArticle,
    NewsletterSubscriber,
    PriceAlertSubscription,
    PropertyGuidance,
    TermsAndCondition,
)


class HotTopicSerializer(serializers.ModelSerializer):
    articles_count = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()

    class Meta:
        model = HotTopic
        fields = [
            "id",
            "title",
            "slug",
            "description",
            "icon_name",
            "cover_image_url",
            "display_order",
            "articles_count",
        ]

    def get_articles_count(self, obj):
        return obj.articles.filter(is_published=True).count()

    def get_cover_image_url(self, obj):
        if obj.cover_image:
            request = self.context.get("request")
            return request.build_absolute_uri(obj.cover_image.url) if request else obj.cover_image.url
        return "https://images.unsplash.com/photo-1486406146926-c627a92ad1ab?auto=format&fit=crop&w=800&q=80"


from urllib.parse import urlparse

KNOWN_NEWS_SOURCES = {
    "timesofindia.indiatimes.com": "Times of India",
    "economictimes.indiatimes.com": "The Economic Times",
    "hindustantimes.com": "Hindustan Times",
    "thehindu.com": "The Hindu",
    "indianexpress.com": "The Indian Express",
    "moneycontrol.com": "Moneycontrol",
    "livemint.com": "Mint",
    "ndtv.com": "NDTV",
    "business-standard.com": "Business Standard",
    "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg",
    "cnbc.com": "CNBC",
    "financialexpress.com": "Financial Express",
    "theprint.in": "ThePrint",
    "bbc.com": "BBC News",
    "forbes.com": "Forbes",
}


def extract_source_info(url: str):
    """
    Dynamically extracts publisher name and domain from news URL.
    Does not store any image in the database.
    """
    if not url:
        return {"source_name": "", "domain": ""}
    try:
        parsed = urlparse(url)
        netloc = (parsed.netloc or "").lower().split(":")[0]
        if netloc.startswith("www."):
            netloc = netloc[4:]
        if not netloc:
            return {"source_name": "", "domain": ""}
        if netloc in KNOWN_NEWS_SOURCES:
            name = KNOWN_NEWS_SOURCES[netloc]
        else:
            parts = netloc.split(".")
            name = parts[0].capitalize() if parts else netloc
        return {"source_name": name, "domain": netloc}
    except Exception:
        return {"source_name": "", "domain": ""}


class NewsArticleListSerializer(serializers.ModelSerializer):
    """
    User-facing news article listing serializer.
    Presents:
      1. title
      2. description
      3. news_link (and alias 'link')
      4. source_name & domain (auto-extracted, 0 storage)
    """
    description = serializers.SerializerMethodField()
    link = serializers.CharField(source="news_link", read_only=True)
    source_name = serializers.SerializerMethodField()
    domain = serializers.SerializerMethodField()

    class Meta:
        model = NewsArticle
        fields = [
            "id",
            "title",
            "description",
            "news_link",
            "link",
            "source_name",
            "domain",
            "slug",
            "status",
            "published_at",
            "created_at",
            "views_count",
        ]

    def get_description(self, obj):
        return obj.description or obj.excerpt or obj.content or ""

    def get_source_name(self, obj):
        return extract_source_info(obj.news_link)["source_name"]

    def get_domain(self, obj):
        return extract_source_info(obj.news_link)["domain"]


class NewsArticleDetailSerializer(serializers.ModelSerializer):
    """
    Detailed user-facing news article serializer.
    Presents:
      1. title
      2. description
      3. news_link (and alias 'link')
      4. source_name & domain (auto-extracted, 0 storage)
    """
    description = serializers.SerializerMethodField()
    link = serializers.CharField(source="news_link", read_only=True)
    source_name = serializers.SerializerMethodField()
    domain = serializers.SerializerMethodField()

    class Meta:
        model = NewsArticle
        fields = [
            "id",
            "title",
            "description",
            "news_link",
            "link",
            "source_name",
            "domain",
            "slug",
            "status",
            "published_at",
            "created_at",
            "views_count",
            "likes_count",
            "comments_count",
        ]

    def get_description(self, obj):
        return obj.description or obj.excerpt or obj.content or ""

    def get_source_name(self, obj):
        return extract_source_info(obj.news_link)["source_name"]

    def get_domain(self, obj):
        return extract_source_info(obj.news_link)["domain"]


class LocalityPriceTrendSerializer(serializers.ModelSerializer):
    """Matches the 'By Locality' table in RatesAndTrends.jsx."""
    avgPrice = serializers.SerializerMethodField()
    change = serializers.DecimalField(source="price_change_yoy_percentage", max_digits=5, decimal_places=2)
    trend = serializers.CharField(source="trend_direction")
    locality = serializers.CharField(source="locality_name")

    class Meta:
        model = LocalityPriceTrend
        fields = [
            "id",
            "locality",
            "avgPrice",
            "change",
            "trend",
            "property_category",
            "rank",
            "insight_text",
            "rental_yield_percentage",
        ]

    def get_avgPrice(self, obj):
        return int(obj.avg_price_per_sqft)


class CityMarketOverviewSerializer(serializers.ModelSerializer):
    """Matches the 'Overview' & 'Price Trends' tabs in RatesAndTrends.jsx."""
    avg_residential_formatted = serializers.SerializerMethodField()
    avg_commercial_formatted = serializers.SerializerMethodField()

    class Meta:
        model = CityMarketOverview
        fields = [
            "city_name",
            "avg_residential_price",
            "avg_residential_formatted",
            "residential_change_yoy",
            "avg_commercial_price",
            "avg_commercial_formatted",
            "commercial_change_yoy",
            "market_growth_percentage",
            "active_listings_count",
            "market_summary_text",
            "yearly_price_history",
        ]

    def get_avg_residential_formatted(self, obj):
        return f"₹{int(obj.avg_residential_price):,}/sq.ft"

    def get_avg_commercial_formatted(self, obj):
        return f"₹{int(obj.avg_commercial_price):,}/sq.ft"


class PriceAlertSubscriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceAlertSubscription
        fields = [
            "email",
            "city_name",
            "locality_name",
            "property_category",
            "target_price_per_sqft",
        ]


def check_is_own_banner(obj, request):
    user = getattr(request, "user", None) if request else None
    if not user or not user.is_authenticated:
        return False
    if obj.user_id and obj.user_id == getattr(user, "pk", None):
        return True
    if obj.user and obj.user == user:
        return True
    user_email = getattr(user, "email", None)
    if user_email and obj.advertiser_email and obj.advertiser_email.lower().strip() == user_email.lower().strip():
        return True
    if hasattr(obj, "property_requests"):
        pr_qs = obj.property_requests.all()
        if user_email:
            if pr_qs.filter(Q(user=user) | Q(submitter_email__iexact=user_email)).exists():
                return True
        elif pr_qs.filter(user=user).exists():
            return True
    return False


def get_banner_request_id(obj):
    if hasattr(obj, "property_requests"):
        pr = obj.property_requests.first()
        if pr:
            return pr.request_id
    return None


from .queue_services import calculate_banner_queue_info


class BannerCampaignSerializer(serializers.ModelSerializer):
    """Public-facing banner serializer (for hero sliders, featured sections)."""
    banner_image_url = serializers.SerializerMethodField()
    placement_display = serializers.CharField(source="get_placement_display", read_only=True)
    is_own = serializers.SerializerMethodField()
    is_my_banner = serializers.SerializerMethodField()
    is_on = serializers.BooleanField(source="is_active", read_only=True)
    is_live = serializers.SerializerMethodField(read_only=True)
    isLive = serializers.SerializerMethodField(read_only=True)
    is_banner_posted = serializers.SerializerMethodField(read_only=True)
    isBannerPosted = serializers.SerializerMethodField(read_only=True)
    banner_campaign_id = serializers.IntegerField(source="id", read_only=True)
    bannerCampaignId = serializers.IntegerField(source="id", read_only=True)
    status = serializers.SerializerMethodField(read_only=True)
    request_id = serializers.SerializerMethodField()
    queue_details = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    ad_text = serializers.SerializerMethodField()
    advertiser_email = serializers.SerializerMethodField()
    advertiser_phone = serializers.SerializerMethodField()
    target_url = serializers.SerializerMethodField()
    ad_detail_url = serializers.SerializerMethodField()
    adDetailUrl = serializers.SerializerMethodField()
    gallery_images = serializers.SerializerMethodField()
    linked_entity = serializers.SerializerMethodField()
    can_enquire = serializers.SerializerMethodField()

    class Meta:
        model = BannerCampaign
        fields = [
            "id",
            "title",
            "advertiser_name",
            "advertiser_email",
            "advertiser_phone",
            "banner_image_url",
            "target_url",
            "ad_detail_url",
            "adDetailUrl",
            "cta_text",
            "ad_text",
            "alt_text",
            "description",
            "placement",
            "placement_display",
            "target_city",
            "target_locality",
            "banner_plan",
            "plan_price",
            "duration_days",
            "queue_status",
            "activated_at",
            "queue_joined_at",
            "is_pinned",
            "display_priority",
            "queue_details",
            "gallery_images",
            "linked_entity",
            "can_enquire",
            "start_date",
            "end_date",
            "is_active",
            "is_on",
            "is_live",
            "isLive",
            "is_banner_posted",
            "isBannerPosted",
            "banner_campaign_id",
            "bannerCampaignId",
            "status",
            "is_own",
            "is_my_banner",
            "request_id",
            "impressions_count",
            "clicks_count",
        ]

    def get_is_live(self, obj):
        today = timezone.localdate()
        return bool(
            obj.is_active
            and str(obj.queue_status).upper() == "ACTIVE"
            and (not obj.end_date or obj.end_date >= today)
        )

    def get_isLive(self, obj):
        return self.get_is_live(obj)

    def get_is_banner_posted(self, obj):
        return True

    def get_isBannerPosted(self, obj):
        return True

    def get_status(self, obj):
        today = timezone.localdate()
        if obj.end_date and obj.end_date < today:
            return "expired"
        return str(obj.queue_status or "").lower()

    def get_description(self, obj):
        if getattr(obj, "description", None) and str(obj.description).strip():
            return obj.description
        req = getattr(obj, "property_requests", None)
        first_req = req.first() if req else None
        if first_req and getattr(first_req, "description", None) and str(first_req.description).strip():
            return first_req.description
        return getattr(obj, "ad_text", "") or ""

    def get_ad_text(self, obj):
        if getattr(obj, "ad_text", None) and str(obj.ad_text).strip():
            return obj.ad_text
        desc = getattr(obj, "description", None)
        if desc and str(desc).strip():
            return str(desc)[:280]
        req = getattr(obj, "property_requests", None)
        first_req = req.first() if req else None
        if first_req and getattr(first_req, "description", None):
            return str(first_req.description)[:280]
        return ""

    def get_advertiser_email(self, obj):
        if getattr(obj, "advertiser_email", None) and str(obj.advertiser_email).strip():
            return obj.advertiser_email
        req = getattr(obj, "property_requests", None)
        first_req = req.first() if req else None
        if first_req and getattr(first_req, "submitter_email", None):
            return first_req.submitter_email
        if obj.user and getattr(obj.user, "email", None):
            return obj.user.email
        return ""

    def get_advertiser_phone(self, obj):
        if getattr(obj, "advertiser_phone", None) and str(obj.advertiser_phone).strip():
            return obj.advertiser_phone
        req = getattr(obj, "property_requests", None)
        first_req = req.first() if req else None
        if first_req and getattr(first_req, "submitter_phone", None):
            return first_req.submitter_phone
        if obj.user and getattr(obj.user, "mobile_number", None):
            return obj.user.mobile_number
        return ""

    def get_target_url(self, obj):
        if getattr(obj, "target_url", None) and str(obj.target_url).strip():
            return obj.target_url.strip()
        req = getattr(obj, "property_requests", None)
        first_req = req.first() if req else None
        if first_req:
            if getattr(first_req, "property_listing", None):
                return f"/properties/{first_req.property_listing.listing_id}"
            if getattr(first_req, "builder_project", None):
                return f"/projects/{first_req.builder_project.project_id}"
            if getattr(first_req, "service_listing", None):
                sl = first_req.service_listing
                is_venue = getattr(sl, "provider_type", "") in (
                    "venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn", "VENUE_HALL"
                )
                return f"/services/venues/{sl.listing_id}" if is_venue else f"/services/{str(sl.provider_type).lower()}/{sl.listing_id}"
        return f"/ads/{obj.id}"

    def get_ad_detail_url(self, obj):
        return f"/ads/{obj.id}"

    def get_adDetailUrl(self, obj):
        return self.get_ad_detail_url(obj)

    def get_gallery_images(self, obj):
        request = self.context.get("request")
        images = []
        if obj.banner_image:
            try:
                img_url = request.build_absolute_uri(obj.banner_image.url) if request else obj.banner_image.url
                images.append(img_url)
            except Exception:
                pass

        req = getattr(obj, "property_requests", None)
        first_req = req.first() if req else None
        if first_req:
            if hasattr(first_req, "media_files"):
                for m in first_req.media_files.filter(file_type="image"):
                    if m.file:
                        try:
                            m_url = request.build_absolute_uri(m.file.url) if request else m.file.url
                            if m_url not in images:
                                images.append(m_url)
                        except Exception:
                            pass
            if hasattr(first_req, "images_urls") and first_req.images_urls:
                for u in first_req.images_urls:
                    if u and u not in images:
                        images.append(u)
        return images

    def get_linked_entity(self, obj):
        req = getattr(obj, "property_requests", None)
        first_req = req.first() if req else None
        if not first_req:
            return None

        if getattr(first_req, "property_listing", None):
            pl = first_req.property_listing
            return {
                "type": "property",
                "id": pl.listing_id,
                "title": getattr(pl, "title", ""),
                "price": float(pl.expected_price) if getattr(pl, "expected_price", None) else None,
                "city": getattr(pl, "city", ""),
                "locality": getattr(pl, "locality", ""),
                "property_type": getattr(pl, "property_type", ""),
                "detail_url": f"/detail/{pl.listing_id}",
            }
        elif getattr(first_req, "builder_project", None):
            bp = first_req.builder_project
            return {
                "type": "project",
                "id": bp.project_id,
                "title": getattr(bp, "project_name", "") or getattr(bp, "name", ""),
                "developer_name": getattr(bp, "developer_name", ""),
                "city": getattr(bp, "city", ""),
                "locality": getattr(bp, "locality", ""),
                "detail_url": f"/project/{bp.project_id}",
            }
        elif getattr(first_req, "service_listing", None):
            sl = first_req.service_listing
            is_venue = getattr(sl, "provider_type", "") in (
                "venue_rental", "mandap", "banquet", "convention", "party_hall", "open_lawn", "VENUE_HALL"
            )
            return {
                "type": "service",
                "id": sl.listing_id,
                "title": getattr(sl, "business_name", "") or getattr(sl, "service_name", ""),
                "provider_type": getattr(sl, "provider_type", ""),
                "detail_url": f"/hall/{sl.listing_id}" if is_venue else f"/service/{sl.listing_id}",
            }
        return {
            "type": "advertisement",
            "post_type": getattr(first_req, "post_type", "Advertisement"),
            "detail_url": f"/ads/{obj.id}",
        }

    def get_can_enquire(self, obj):
        return True

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        ret["bannerImageUrl"] = ret.get("banner_image_url")
        ret["placementDisplay"] = ret.get("placement_display")
        ret["isOwn"] = ret.get("is_own")
        ret["isMyBanner"] = ret.get("is_my_banner")
        ret["isOn"] = ret.get("is_on")
        ret["isLive"] = ret.get("is_live")
        ret["isBannerPosted"] = True
        ret["requestId"] = ret.get("request_id")
        ret["queueDetails"] = ret.get("queue_details")
        ret["queueStatus"] = ret.get("queue_status")
        ret["bannerPlan"] = ret.get("banner_plan")
        ret["planPrice"] = ret.get("plan_price")
        ret["durationDays"] = ret.get("duration_days")
        ret["startDate"] = ret.get("start_date")
        ret["endDate"] = ret.get("end_date")
        ret["isActive"] = ret.get("is_active")
        ret["targetCity"] = ret.get("target_city")
        ret["targetLocality"] = ret.get("target_locality")
        views = int(instance.impressions_count or 0)
        clicks = int(instance.clicks_count or 0)
        ctr = round((clicks / views * 100), 2) if views > 0 else 0.0
        ctr_str = f"{ctr:.2f}%"

        try:
            from Enquiry.models import Enquiry
            enq_count = Enquiry.objects.filter(listing_id=f"AD-{instance.id}", is_deleted=False).count()
        except Exception:
            enq_count = 0

        ret["impressionsCount"] = views
        ret["impressions_count"] = views
        ret["impressions"] = views
        ret["viewsCount"] = views
        ret["views_count"] = views
        ret["views"] = views
        ret["clicksCount"] = clicks
        ret["clicks_count"] = clicks
        ret["clicks"] = clicks
        ret["ctr"] = ctr
        ret["ctr_percent"] = ctr_str
        ret["ctrPercent"] = ctr_str
        ret["click_through_rate"] = ctr
        ret["clickThroughRate"] = ctr
        ret["enquiries_count"] = enq_count
        ret["enquiriesCount"] = enq_count
        ret["advertiserName"] = ret.get("advertiser_name")
        ret["advertiserEmail"] = ret.get("advertiser_email") or ""
        ret["advertiserPhone"] = ret.get("advertiser_phone") or ""
        target_destination = ret.get("target_url") or f"/ads/{instance.id}"
        ret["targetUrl"] = target_destination
        ret["target_url"] = target_destination
        ret["adDetailUrl"] = f"/ads/{instance.id}"
        ret["ad_detail_url"] = f"/ads/{instance.id}"
        ret["ctaText"] = ret.get("cta_text") or "Explore"
        ret["adText"] = ret.get("ad_text") or ""
        ret["altText"] = ret.get("alt_text") or ""
        ret["description"] = ret.get("description") or ""
        ret["galleryImages"] = ret.get("gallery_images") or []
        ret["linkedEntity"] = ret.get("linked_entity")
        ret["canEnquire"] = True
        ret["bannerCampaignId"] = ret.get("id")

        # Nested ad details object for drop-in modal/card UI consumption
        ret["adDetails"] = {
            "id": instance.id,
            "title": instance.title,
            "headline": ret.get("ad_text") or "",
            "description": ret.get("description") or "",
            "imageUrl": ret.get("banner_image_url"),
            "galleryImages": ret.get("gallery_images") or [],
            "advertiser": {
                "name": ret.get("advertiser_name") or "Advertiser",
                "phone": ret.get("advertiser_phone") or "",
                "email": ret.get("advertiser_email") or "",
            },
            "location": {
                "city": ret.get("target_city") or "All Cities",
                "locality": ret.get("target_locality") or "",
            },
            "ctaText": ret.get("cta_text") or "Explore",
            "targetUrl": target_destination,
            "adDetailUrl": f"/ads/{instance.id}",
            "linkedEntity": ret.get("linked_entity"),
            "canEnquire": True,
            "viewsCount": views,
            "views_count": views,
            "clicksCount": clicks,
            "clicks_count": clicks,
            "ctr": ctr,
            "ctrPercent": ctr_str,
            "enquiriesCount": enq_count,
            "enquiries_count": enq_count,
        }
        return ret

    def get_banner_image_url(self, obj):
        if obj.banner_image:
            try:
                if hasattr(obj.banner_image, "path") and not os.path.exists(obj.banner_image.path):
                    return "https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&w=1200&q=80"
            except Exception:
                pass
            request = self.context.get("request")
            return request.build_absolute_uri(obj.banner_image.url) if request else obj.banner_image.url
        return "https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&w=1200&q=80"

    def get_is_own(self, obj):
        return check_is_own_banner(obj, self.context.get("request"))

    def get_is_my_banner(self, obj):
        return self.get_is_own(obj)

    def get_request_id(self, obj):
        return get_banner_request_id(obj)

    def get_queue_details(self, obj):
        return calculate_banner_queue_info(obj)


class PublicBannerDetailSerializer(BannerCampaignSerializer):
    """
    Public ad detail serializer for buyers and visitors to view complete details of an ad:
    - Title, headline, full description, high-res images
    - Submitter / Advertiser contact details (phone, email)
    - Linked listing details (property, builder project, or service)
    - Action links (tel, mailto, target_url, CTA, request_callback_url, enquiry_url)
    - Enquiry capability
    """
    request_callback_url = serializers.SerializerMethodField()
    enquiry_url = serializers.SerializerMethodField()

    class Meta(BannerCampaignSerializer.Meta):
        fields = BannerCampaignSerializer.Meta.fields + [
            "request_callback_url",
            "enquiry_url",
        ]

    def get_request_callback_url(self, obj):
        return f"/api/content/ads/{obj.id}/request-callback/"

    def get_enquiry_url(self, obj):
        return f"/api/content/ads/{obj.id}/enquiry/"

    def get_banner_image_url(self, obj):
        if obj.banner_image:
            try:
                if hasattr(obj.banner_image, "path") and not os.path.exists(obj.banner_image.path):
                    return "https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&w=1200&q=80"
            except Exception:
                pass
            request = self.context.get("request")
            return request.build_absolute_uri(obj.banner_image.url) if request else obj.banner_image.url
        return "https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&w=1200&q=80"

    def get_is_own(self, obj):
        return check_is_own_banner(obj, self.context.get("request"))

    def get_is_my_banner(self, obj):
        return self.get_is_own(obj)

    def get_request_id(self, obj):
        return get_banner_request_id(obj)

    def get_queue_details(self, obj):
        return calculate_banner_queue_info(obj)


class AdminBannerCampaignSerializer(serializers.ModelSerializer):
    """Full Admin CRUD serializer for BannerCampaign matching the frontend Add Banner form."""
    banner_image_url = serializers.SerializerMethodField(read_only=True)
    banner_image = serializers.ImageField(required=False, allow_null=True)
    placement_display = serializers.CharField(source="get_placement_display", read_only=True)
    is_own = serializers.SerializerMethodField(read_only=True)
    is_my_banner = serializers.SerializerMethodField(read_only=True)
    is_on = serializers.BooleanField(source="is_active", read_only=True)
    is_live = serializers.SerializerMethodField(read_only=True)
    isLive = serializers.SerializerMethodField(read_only=True)
    is_banner_posted = serializers.SerializerMethodField(read_only=True)
    isBannerPosted = serializers.SerializerMethodField(read_only=True)
    banner_campaign_id = serializers.IntegerField(source="id", read_only=True)
    bannerCampaignId = serializers.IntegerField(source="id", read_only=True)
    status = serializers.SerializerMethodField(read_only=True)
    request_id = serializers.SerializerMethodField(read_only=True)
    queue_details = serializers.SerializerMethodField(read_only=True)

    # User lookup info
    user_id = serializers.SerializerMethodField(read_only=True)
    user_name = serializers.SerializerMethodField(read_only=True)
    user_role = serializers.SerializerMethodField(read_only=True)
    user_email = serializers.SerializerMethodField(read_only=True)
    # Callback & enquiry metrics
    callback_requests_count = serializers.SerializerMethodField(read_only=True)
    unique_callback_users = serializers.SerializerMethodField(read_only=True)
    enquiries_count = serializers.SerializerMethodField(read_only=True)
    # Write: link by user pk
    user = serializers.PrimaryKeyRelatedField(
        queryset=__import__("django.contrib.auth", fromlist=["get_user_model"]).get_user_model().objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
    )

    class Meta:
        from .models import BannerCampaign
        model = BannerCampaign
        fields = [
            "id",
            # Linked user
            "user",
            "user_id",
            "user_name",
            "user_role",
            "user_email",
            # Basic Info
            "title",
            "advertiser_name",
            "advertiser_email",
            "advertiser_phone",
            # Banner Media
            "banner_image",
            "banner_image_url",
            "target_url",
            "cta_text",
            "ad_text",
            "alt_text",
            "description",
            # Targeting
            "placement",
            "placement_display",
            "target_city",
            "target_locality",
            # Plan & Priority Queue
            "banner_plan",
            "plan_price",
            "duration_days",
            "queue_status",
            "activated_at",
            "queue_joined_at",
            "is_pinned",
            "display_priority",
            "queue_details",
            # Schedule & Status
            "start_date",
            "end_date",
            "is_active",
            "is_on",
            "is_live",
            "isLive",
            "is_banner_posted",
            "isBannerPosted",
            "banner_campaign_id",
            "bannerCampaignId",
            "status",
            "is_own",
            "is_my_banner",
            "request_id",
            "impressions_count",
            "clicks_count",
            "callback_requests_count",
            "unique_callback_users",
            "enquiries_count",
            "created_at",
        ]
        read_only_fields = ["id", "impressions_count", "clicks_count", "created_at"]

    def _get_ad_enquiries(self, obj):
        if not hasattr(obj, "_cached_ad_enquiries"):
            from Enquiry.models import Enquiry
            obj._cached_ad_enquiries = list(
                Enquiry.objects.filter(listing_id=f"AD-{obj.id}", is_deleted=False).only("enquiry_type", "buyer_id", "mobile")
            )
        return obj._cached_ad_enquiries

    def _get_ad_callbacks(self, obj):
        if not hasattr(obj, "_cached_ad_callbacks"):
            from .models import AdCallbackRequest
            obj._cached_ad_callbacks = list(
                AdCallbackRequest.objects.filter(banner_id=obj.id).only("buyer_id", "mobile")
            )
        return obj._cached_ad_callbacks

    def get_callback_requests_count(self, obj):
        return len(self._get_ad_callbacks(obj))

    def get_unique_callback_users(self, obj):
        return len({(c.buyer_id or c.mobile) for c in self._get_ad_callbacks(obj)})

    def get_enquiries_count(self, obj):
        return len(self._get_ad_enquiries(obj))

    def get_is_live(self, obj):
        today = timezone.localdate()
        return bool(
            obj.is_active
            and str(obj.queue_status).upper() == "ACTIVE"
            and (not obj.end_date or obj.end_date >= today)
        )

    def get_isLive(self, obj):
        return self.get_is_live(obj)

    def get_is_banner_posted(self, obj):
        return True

    def get_isBannerPosted(self, obj):
        return True

    def get_status(self, obj):
        today = timezone.localdate()
        if obj.end_date and obj.end_date < today:
            return "expired"
        return str(obj.queue_status or "").lower()

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        ret["bannerImageUrl"] = ret.get("banner_image_url")
        ret["placementDisplay"] = ret.get("placement_display")
        ret["isOwn"] = ret.get("is_own")
        ret["isMyBanner"] = ret.get("is_my_banner")
        ret["isOn"] = ret.get("is_on")
        ret["isLive"] = ret.get("is_live")
        ret["isBannerPosted"] = True
        ret["requestId"] = ret.get("request_id")
        ret["queueDetails"] = ret.get("queue_details")
        ret["queueStatus"] = ret.get("queue_status")
        ret["bannerPlan"] = ret.get("banner_plan")
        ret["planPrice"] = ret.get("plan_price")
        ret["durationDays"] = ret.get("duration_days")
        ret["startDate"] = ret.get("start_date")
        ret["endDate"] = ret.get("end_date")
        ret["isActive"] = ret.get("is_active")
        ret["targetCity"] = ret.get("target_city")
        ret["targetLocality"] = ret.get("target_locality")
        views = int(instance.impressions_count or 0)
        clicks = int(instance.clicks_count or 0)
        ctr = round((clicks / views * 100), 2) if views > 0 else 0.0
        ctr_str = f"{ctr:.2f}%"

        try:
            from Enquiry.models import Enquiry
            enq_count = Enquiry.objects.filter(listing_id=f"AD-{instance.id}", is_deleted=False).count()
        except Exception:
            enq_count = 0

        ret["impressionsCount"] = views
        ret["impressions_count"] = views
        ret["impressions"] = views
        ret["viewsCount"] = views
        ret["views_count"] = views
        ret["views"] = views
        ret["clicksCount"] = clicks
        ret["clicks_count"] = clicks
        ret["clicks"] = clicks
        ret["ctr"] = ctr
        ret["ctr_percent"] = ctr_str
        ret["ctrPercent"] = ctr_str
        ret["click_through_rate"] = ctr
        ret["clickThroughRate"] = ctr
        ret["enquiries_count"] = enq_count
        ret["enquiriesCount"] = enq_count
        ret["advertiserName"] = ret.get("advertiser_name")
        ret["advertiserEmail"] = ret.get("advertiser_email")
        ret["advertiserPhone"] = ret.get("advertiser_phone")
        ret["targetUrl"] = ret.get("target_url")
        ret["ctaText"] = ret.get("cta_text")
        ret["adText"] = ret.get("ad_text")
        ret["altText"] = ret.get("alt_text")
        ret["bannerCampaignId"] = ret.get("id")
        return ret

    def get_banner_image_url(self, obj):
        if obj.banner_image:
            try:
                if hasattr(obj.banner_image, "path") and not os.path.exists(obj.banner_image.path):
                    return "https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&w=1200&q=80"
            except Exception:
                pass
            request = self.context.get("request")
            return request.build_absolute_uri(obj.banner_image.url) if request else obj.banner_image.url
        return "https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&w=1200&q=80"

    def get_is_own(self, obj):
        return check_is_own_banner(obj, self.context.get("request"))

    def get_is_my_banner(self, obj):
        return self.get_is_own(obj)

    def get_queue_details(self, obj):
        return calculate_banner_queue_info(obj)

    def get_request_id(self, obj):
        return get_banner_request_id(obj)

    def get_user_id(self, obj):
        return str(obj.user.pk) if obj.user else None

    def get_user_name(self, obj):
        return getattr(obj.user, "name", None) or getattr(obj.user, "get_full_name", lambda: None)() if obj.user else None

    def get_user_role(self, obj):
        return getattr(obj.user, "role", None) if obj.user else None

    def get_user_email(self, obj):
        return getattr(obj.user, "email", None) if obj.user else None

    def to_internal_value(self, data):
        # Normalize camelCase aliases from frontend
        if hasattr(data, "dict"):
            data = {k: data.get(k) for k in data}
        else:
            data = dict(data)

        alias_map = {
            "advertiserName": "advertiser_name",
            "advertiserEmail": "advertiser_email",
            "advertiserPhone": "advertiser_phone",
            "targetUrl": "target_url",
            "ctaText": "cta_text",
            "adText": "ad_text",
            "altText": "alt_text",
            "targetCity": "target_city",
            "targetLocality": "target_locality",
            "bannerPlan": "banner_plan",
            "selectedPlanId": "banner_plan",
            "plan": "banner_plan",
            "startDate": "start_date",
            "endDate": "end_date",
            "isActive": "is_active",
            "userId": "user",
            "selectedUserId": "user",
        }
        for alias, canonical in alias_map.items():
            if alias in data and canonical not in data:
                data[canonical] = data[alias]

        if "banner_plan" in data and data["banner_plan"]:
            data["banner_plan"] = str(data["banner_plan"]).strip().upper()

        return super().to_internal_value(data)


class NewsletterSubscribeSerializer(serializers.Serializer):
    email = serializers.EmailField()


class AdminNewsArticleSerializer(serializers.ModelSerializer):
    """
    Admin serializer for creating, reading, editing/updating (PUT/PATCH), and deleting News Articles.
    Streamlined to 3 core fields:
      - title
      - description
      - news_link (accepts aliases: link, url, newsLink)
    """
    description = serializers.CharField(required=False, allow_blank=True)
    news_link = serializers.CharField(required=False, allow_blank=True)
    link = serializers.CharField(required=False, write_only=True)
    url = serializers.CharField(required=False, write_only=True)
    newsLink = serializers.CharField(required=False, write_only=True)

    class Meta:
        model = NewsArticle
        fields = [
            "id",
            "title",
            "description",
            "news_link",
            "link",
            "url",
            "newsLink",
            "slug",
            "status",
            "is_published",
            "published_at",
            "created_at",
            "updated_at",
            "views_count",
        ]
        read_only_fields = ["id", "slug", "views_count", "created_at", "updated_at"]

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        # Normalize link aliases and auto-prepend https:// if missing
        link_val = data.get("news_link") or data.get("link") or data.get("url") or data.get("newsLink")
        if link_val is not None:
            link_str = str(link_val).strip()
            if link_str and not (link_str.startswith("http://") or link_str.startswith("https://")):
                link_str = "https://" + link_str
            data["news_link"] = link_str
        # Normalize description from content or excerpt if missing
        if not data.get("description"):
            if data.get("content"):
                data["description"] = data.get("content")
            elif data.get("excerpt"):
                data["description"] = data.get("excerpt")
        return super().to_internal_value(data)

    def create(self, validated_data):
        validated_data.pop("link", None)
        validated_data.pop("url", None)
        validated_data.pop("newsLink", None)
        if "status" in validated_data:
            validated_data["is_published"] = (validated_data["status"] == "published")
        else:
            validated_data["status"] = "published"
            validated_data["is_published"] = True
        return super().create(validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("link", None)
        validated_data.pop("url", None)
        validated_data.pop("newsLink", None)
        if "status" in validated_data:
            validated_data["is_published"] = (validated_data["status"] == "published")
        return super().update(instance, validated_data)

    def to_representation(self, instance):
        desc = instance.description or instance.excerpt or instance.content or ""
        link_url = instance.news_link or ""
        source_info = extract_source_info(link_url)
        return {
            "id": instance.id,
            "title": instance.title,
            "description": desc,
            "news_link": link_url,
            "link": link_url,
            "source_name": source_info["source_name"],
            "domain": source_info["domain"],
            "slug": instance.slug,
            "status": instance.status,
            "is_published": instance.is_published,
            "published_at": instance.published_at.isoformat() if instance.published_at else None,
            "created_at": instance.created_at.isoformat() if instance.created_at else None,
            "updated_at": instance.updated_at.isoformat() if instance.updated_at else None,
            "views_count": instance.views_count,
        }


class AdminHotTopicSerializer(serializers.ModelSerializer):
    """
    Serializer for Admin Hot Topic management.
    """
    label = serializers.CharField(required=False, write_only=True)
    count = serializers.CharField(required=False, write_only=True)
    iconKey = serializers.CharField(required=False, write_only=True)

    class Meta:
        model = HotTopic
        fields = [
            "id",
            "title",
            "slug",
            "description",
            "cover_image",
            "cover_image_url",
            "icon_name",
            "reads_count_label",
            "categories",
            "display_order",
            "is_active",
            "created_at",
            # write-only aliases
            "label",
            "count",
            "iconKey",
        ]
        read_only_fields = ["id", "slug", "created_at"]

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        if "label" in data and "title" not in data:
            data["title"] = data["label"]
        if "count" in data and "reads_count_label" not in data:
            data["reads_count_label"] = data["count"]
        if "iconKey" in data and "icon_name" not in data:
            data["icon_name"] = data["iconKey"]
        if "image" in data and "cover_image_url" not in data and isinstance(data["image"], str):
            data["cover_image_url"] = data["image"]
        return super().to_internal_value(data)

    def create(self, validated_data):
        if "label" in validated_data:
            validated_data["title"] = validated_data.pop("label")
        if "count" in validated_data:
            validated_data["reads_count_label"] = validated_data.pop("count")
        if "iconKey" in validated_data:
            validated_data["icon_name"] = validated_data.pop("iconKey")

        if "categories" in validated_data and isinstance(validated_data["categories"], str):
            import json
            try:
                validated_data["categories"] = json.loads(validated_data["categories"])
            except Exception:
                validated_data["categories"] = [c.strip() for c in validated_data["categories"].split(",") if c.strip()]

        return super().create(validated_data)

    def update(self, instance, validated_data):
        if "label" in validated_data:
            validated_data["title"] = validated_data.pop("label")
        if "count" in validated_data:
            validated_data["reads_count_label"] = validated_data.pop("count")
        if "iconKey" in validated_data:
            validated_data["icon_name"] = validated_data.pop("iconKey")

        if "categories" in validated_data and isinstance(validated_data["categories"], str):
            import json
            try:
                validated_data["categories"] = json.loads(validated_data["categories"])
            except Exception:
                validated_data["categories"] = [c.strip() for c in validated_data["categories"].split(",") if c.strip()]

        return super().update(instance, validated_data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")

        image_url = ""
        if instance.cover_image:
            image_url = request.build_absolute_uri(instance.cover_image.url) if request else instance.cover_image.url
        elif instance.cover_image_url:
            image_url = instance.cover_image_url

        data["label"] = instance.title
        data["count"] = instance.reads_count_label or "0+ reads"
        data["image"] = image_url
        data["iconKey"] = instance.icon_name or "newspaper"
        data["articles_count"] = instance.articles.count()
        return data


class ContactUsCreateSerializer(serializers.ModelSerializer):
    """Public/buyer Contact Us submission serializer with email & phone validation."""
    mobile = serializers.CharField(max_length=20, required=True)
    email = serializers.EmailField(required=True)

    class Meta:
        from .models import ContactUsSubmission
        model = ContactUsSubmission
        fields = ["id", "name", "mobile", "email", "message", "status", "created_at"]
        read_only_fields = ["id", "status", "created_at"]

    def validate_mobile(self, value):
        import re
        digits = re.sub(r"\D", "", value or "")
        if len(digits) < 10 or len(digits) > 15:
            raise serializers.ValidationError("Enter a valid mobile number (10 to 15 digits).")
        return value.strip()


class BuyerContactUsHistorySerializer(serializers.ModelSerializer):
    """Buyer-facing Contact Us history serializer (hides internal admin_notes)."""
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        from .models import ContactUsSubmission
        model = ContactUsSubmission
        fields = [
            "id",
            "name",
            "mobile",
            "email",
            "message",
            "status",
            "status_display",
            "admin_reply",
            "resolved_at",
            "created_at",
            "updated_at",
        ]


class AdminContactUsSerializer(serializers.ModelSerializer):
    """Admin serializer for viewing, assigning, replying, and resolving Contact Us submissions."""
    user_id = serializers.SerializerMethodField(read_only=True)
    assigned_to_user_id = serializers.SerializerMethodField(read_only=True)
    assigned_to_name = serializers.SerializerMethodField(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        from .models import ContactUsSubmission
        model = ContactUsSubmission
        fields = [
            "id",
            "user_id",
            "assigned_to",
            "assigned_to_user_id",
            "assigned_to_name",
            "name",
            "mobile",
            "email",
            "message",
            "status",
            "status_display",
            "admin_notes",
            "admin_reply",
            "resolved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "user_id", "assigned_to_user_id", "assigned_to_name", "name", "mobile", "email", "message", "created_at", "updated_at"]

    def get_user_id(self, obj):
        return obj.user.user_id if obj.user else None

    def get_assigned_to_user_id(self, obj):
        return obj.assigned_to.user_id if obj.assigned_to else None

    def get_assigned_to_name(self, obj):
        return obj.assigned_to.name if obj.assigned_to else None

    def validate_assigned_to(self, value):
        if value is not None:
            role_str = str(getattr(value, "role", "")).upper()
            if not (getattr(value, "is_admin", False) or role_str == "ADMIN"):
                raise serializers.ValidationError("assigned_to must be an admin user.")
        return value


class AdCallbackCreateSerializer(serializers.ModelSerializer):
    """Dedicated serializer for Advertise With Us callback requests."""
    mobile = serializers.CharField(max_length=20, required=True)
    email = serializers.EmailField(required=True)

    class Meta:
        from .models import AdCallbackRequest
        model = AdCallbackRequest
        fields = ["id", "banner", "name", "mobile", "email", "message", "status", "created_at"]
        read_only_fields = ["id", "banner", "status", "created_at"]

    def validate_mobile(self, value):
        import re
        digits = re.sub(r"\D", "", value or "")
        if len(digits) < 10 or len(digits) > 15:
            raise serializers.ValidationError("Enter a valid mobile number (10 to 15 digits).")
        return value.strip()


class AdCallbackRequestSerializer(serializers.ModelSerializer):
    """Serializer for advertisers and admins to view/manage Ad Callback Requests."""
    banner_title = serializers.CharField(source="banner.title", read_only=True)
    advertiser_user_id = serializers.SerializerMethodField(read_only=True)
    advertiser_name = serializers.SerializerMethodField(read_only=True)
    buyer_user_id = serializers.SerializerMethodField(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        from .models import AdCallbackRequest
        model = AdCallbackRequest
        fields = [
            "id",
            "banner",
            "banner_title",
            "advertiser_user_id",
            "advertiser_name",
            "buyer_user_id",
            "name",
            "mobile",
            "email",
            "message",
            "status",
            "status_display",
            "advertiser_notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "banner",
            "banner_title",
            "advertiser_user_id",
            "advertiser_name",
            "buyer_user_id",
            "name",
            "mobile",
            "email",
            "message",
            "created_at",
            "updated_at",
        ]

    def get_advertiser_user_id(self, obj):
        return obj.advertiser.user_id if obj.advertiser else None

    def get_advertiser_name(self, obj):
        return obj.advertiser.name if obj.advertiser else (obj.banner.advertiser_name if obj.banner else None)

    def get_buyer_user_id(self, obj):
        return obj.buyer.user_id if obj.buyer else None


class AdminTermsAndConditionSerializer(serializers.ModelSerializer):
    """
    Admin serializer for creating, viewing, editing, toggling status, and deleting
    Terms & Conditions entries (heading + description + is_active).
    """

    class Meta:
        model = TermsAndCondition
        fields = [
            "id",
            "heading",
            "description",
            "is_active",
            "display_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        if "heading" not in data and "title" in data:
            data["heading"] = data["title"]
        if "is_active" not in data and "isActive" in data:
            data["is_active"] = data["isActive"]
        if "display_order" not in data and "displayOrder" in data:
            data["display_order"] = data["displayOrder"]
        return super().to_internal_value(data)

    def validate_heading(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Heading cannot be blank.")
        return cleaned

    def validate_description(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Description cannot be blank.")
        return cleaned


class PublicTermsAndConditionSerializer(serializers.ModelSerializer):
    """Public read-only serializer for active Terms & Conditions shown to users."""

    class Meta:
        model = TermsAndCondition
        fields = [
            "id",
            "heading",
            "description",
            "display_order",
            "updated_at",
        ]


class AdminPropertyGuidanceSerializer(serializers.ModelSerializer):
    """
    Admin serializer for creating, viewing, editing, toggling status, and deleting
    Property Guidance cards.
    Supports drafts (empty points when is_active=False), structured checklist points
    (text, optional link_text/link_url, per-point is_active), and auto-updating slugs.
    """

    class Meta:
        model = PropertyGuidance
        fields = [
            "id",
            "title",
            "slug",
            "subtitle",
            "points_heading",
            "points",
            "display_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_internal_value(self, data):
        data = data.copy() if hasattr(data, "copy") else dict(data)
        if "points_heading" not in data and "pointsHeading" in data:
            data["points_heading"] = data["pointsHeading"]
        if "display_order" not in data and "displayOrder" in data:
            data["display_order"] = data["displayOrder"]
        if "is_active" not in data and "isActive" in data:
            data["is_active"] = data["isActive"]
        return super().to_internal_value(data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["points"] = PropertyGuidance.normalize_points(instance.points)
        return data

    def validate_title(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Title cannot be blank.")
        return cleaned

    def validate_subtitle(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Subtitle cannot be blank.")
        return cleaned

    def validate_points_heading(self, value):
        cleaned = (value or "").strip()
        return cleaned or "THINGS TO CONSIDER"

    def validate_points(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Points must be a list of strings or point objects.")

        normalized = []
        for idx, item in enumerate(value):
            if isinstance(item, str):
                text = item.strip()
                if not text:
                    raise serializers.ValidationError(f"Point #{idx + 1} text cannot be blank.")
                normalized.append({
                    "text": text,
                    "link_text": "",
                    "link_url": "",
                    "is_active": True,
                })
            elif isinstance(item, dict):
                text = str(item.get("text") or "").strip()
                if not text:
                    raise serializers.ValidationError(f"Point #{idx + 1} text cannot be blank.")
                link_text = str(item.get("link_text", item.get("linkText", "")) or "").strip()
                link_url = str(item.get("link_url", item.get("linkUrl", "")) or "").strip()
                if link_url and not (
                    link_url.startswith("http://")
                    or link_url.startswith("https://")
                    or link_url.startswith("/")
                ):
                    raise serializers.ValidationError(
                        f"Point #{idx + 1} link_url must start with 'http://', 'https://', or '/'."
                    )
                if link_text and not link_url:
                    raise serializers.ValidationError(
                        f"Point #{idx + 1} requires link_url when link_text is provided."
                    )
                raw_active = item.get("is_active", item.get("isActive", True))
                if isinstance(raw_active, str):
                    is_point_active = raw_active.strip().lower() in ("true", "1", "yes", "active")
                else:
                    is_point_active = bool(raw_active)
                normalized.append({
                    "text": text,
                    "link_text": link_text,
                    "link_url": link_url,
                    "is_active": is_point_active,
                })
            else:
                raise serializers.ValidationError(
                    f"Point #{idx + 1} must be a string or an object with 'text'."
                )
        return normalized

    def validate_slug(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            return ""
        from django.utils.text import slugify
        slugified = slugify(cleaned)
        if not slugified:
            raise serializers.ValidationError("Slug must contain valid characters.")
        qs = PropertyGuidance.objects.filter(slug=slugified)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A property guidance with this slug already exists.")
        return slugified

    def validate(self, attrs):
        is_active = attrs.get(
            "is_active",
            self.instance.is_active if self.instance is not None else True,
        )
        raw_points = attrs.get(
            "points",
            PropertyGuidance.normalize_points(self.instance.points)
            if self.instance is not None
            else [],
        )
        if is_active and not any(p.get("is_active", True) for p in raw_points):
            raise serializers.ValidationError({
                "points": "At least one active point is required when the guide is active."
            })
        return attrs

    def update(self, instance, validated_data):
        from django.utils.text import slugify

        new_title = validated_data.get("title", instance.title)
        title_changed = new_title != instance.title
        old_auto_slug = slugify(instance.title) or "guide"
        slug_provided = "slug" in self.initial_data
        incoming_slug = validated_data.get("slug")

        if incoming_slug == "":
            validated_data["slug"] = instance.generate_unique_slug(new_title)
        elif title_changed and (
            not slug_provided
            or (incoming_slug == instance.slug and instance.slug.startswith(old_auto_slug))
        ):
            validated_data["slug"] = instance.generate_unique_slug(new_title)

        return super().update(instance, validated_data)


class PublicPropertyGuidanceSerializer(serializers.ModelSerializer):
    """Public read-only serializer for active Property Guidance cards."""
    points = serializers.SerializerMethodField()

    class Meta:
        model = PropertyGuidance
        fields = [
            "id",
            "title",
            "slug",
            "subtitle",
            "points_heading",
            "points",
            "display_order",
            "updated_at",
        ]

    def get_points(self, obj):
        return obj.get_active_points()
