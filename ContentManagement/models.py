from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class NewsCategory(models.TextChoices):
    MARKET_TRENDS = "Market Trends", "Market Trends & Insights"
    INVESTMENT = "Investment Advice", "Investment Advice"
    LEGAL_POLICY = "Legal & Policy", "Legal & Policy Updates"
    INFRASTRUCTURE = "City Infrastructure", "City Infrastructure & Growth"
    HOME_IMPROVEMENT = "Home Improvement", "Home Improvement & Decor"
    FINANCE_LOANS = "Finance & Loans", "Finance & Home Loans"


class HotTopic(models.Model):
    """Trending topics carousel (e.g. Smart City Bhubaneswar, Metro Rail Expansion)."""
    title = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    description = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to="content/topics/", blank=True, null=True)
    cover_image_url = models.CharField(max_length=500, blank=True, default="")
    icon_name = models.CharField(max_length=50, blank=True, default="flame", help_text="Lucide icon name")
    reads_count_label = models.CharField(max_length=50, blank=True, default="0+ reads")
    categories = models.JSONField(default=list, blank=True, help_text="List of linked categories, e.g. ['Property', 'Trends']")
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["display_order", "-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class NewsArticle(models.Model):
    """Real estate news, market reports, and buying guides (/news, /news/:id)."""
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=280, unique=True, blank=True)
    hot_topic = models.ForeignKey(
        HotTopic,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="articles",
    )
    category = models.CharField(
        max_length=100,
        default="News",
        blank=True,
    )
    description = models.TextField(blank=True, default="", help_text="News article summary / description")
    news_link = models.URLField(max_length=500, blank=True, default="", help_text="Direct link / source URL for the news")
    excerpt = models.TextField(blank=True, default="", help_text="Short 2-3 line preview summary")
    content = models.TextField(blank=True, default="", help_text="Full article content / HTML")
    cover_image = models.ImageField(upload_to="content/news/covers/", blank=True, null=True)
    cover_image_url = models.CharField(max_length=500, blank=True, default="")
    author_name = models.CharField(max_length=100, default="CityNest", blank=True)
    author_role = models.CharField(max_length=100, blank=True, default="Editor")
    author_bio = models.TextField(blank=True, default="")
    author_avatar = models.ImageField(upload_to="content/authors/", blank=True, null=True)
    read_time = models.CharField(max_length=50, blank=True, default="3 min read")
    read_time_minutes = models.PositiveIntegerField(default=3)
    views_count = models.PositiveIntegerField(default=0)
    likes_count = models.PositiveIntegerField(default=0)
    comments_count = models.PositiveIntegerField(default=0)
    tags = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=20,
        default="published",
        choices=[("draft", "Draft"), ("published", "Published")],
    )

    is_featured = models.BooleanField(default=False)
    is_trending = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    published_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_featured", "-published_at"]

    def save(self, *args, **kwargs):
        # Automatically keep status and is_published in sync
        if self.status:
            self.is_published = (self.status == "published")
        else:
            self.status = "published" if self.is_published else "draft"

        # Cross-populate description, excerpt, and content
        if self.description:
            if not self.excerpt:
                self.excerpt = self.description[:250]
            if not self.content:
                self.content = self.description
        elif self.excerpt or self.content:
            self.description = self.excerpt or self.content

        if not self.slug:
            base_slug = slugify(self.title)
            slug = base_slug
            counter = 1
            while NewsArticle.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title}"


class PropertyCategoryType(models.TextChoices):
    RESIDENTIAL = "residential", "Residential"
    COMMERCIAL = "commercial", "Commercial"
    RETAIL = "retail", "Retail"
    INDUSTRIAL = "industrial", "Industrial"


class LocalityPriceTrend(models.Model):
    """Locality rates and trends table (/rates-and-trends, /price-trend)."""
    locality_name = models.CharField(max_length=150)
    city_name = models.CharField(max_length=100, default="Bhubaneswar")
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    property_category = models.CharField(
        max_length=50,
        choices=PropertyCategoryType.choices,
        default=PropertyCategoryType.RESIDENTIAL,
    )
    avg_price_per_sqft = models.DecimalField(max_digits=10, decimal_places=2, help_text="e.g. 4500.00")
    price_change_yoy_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=7.10, help_text="e.g. +7.1% YoY"
    )
    trend_direction = models.CharField(
        max_length=10,
        choices=[("up", "Upward"), ("down", "Downward"), ("stable", "Stable")],
        default="up",
    )
    rental_yield_percentage = models.DecimalField(max_digits=4, decimal_places=2, default=3.80)
    rank = models.PositiveIntegerField(default=1, help_text="Top performing rank (1, 2, 3...)")
    insight_text = models.CharField(
        max_length=255,
        blank=True,
        help_text="e.g. Strong IT corridor presence driving demand with 7.1% growth.",
    )
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["rank", "-price_change_yoy_percentage"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(f"{self.locality_name}-{self.city_name}-{self.property_category}")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.locality_name}, {self.city_name} — ₹{self.avg_price_per_sqft}/sq.ft ({self.trend_direction})"


class CityMarketOverview(models.Model):
    """City-level overview and historical yearly price bars (/rates-and-trends Overview tab)."""
    city_name = models.CharField(max_length=100, unique=True, default="Bhubaneswar")
    avg_residential_price = models.DecimalField(max_digits=10, decimal_places=2, default=3900.00)
    residential_change_yoy = models.DecimalField(max_digits=5, decimal_places=2, default=5.40)
    avg_commercial_price = models.DecimalField(max_digits=10, decimal_places=2, default=5200.00)
    commercial_change_yoy = models.DecimalField(max_digits=5, decimal_places=2, default=4.00)
    market_growth_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=6.20)
    active_listings_count = models.CharField(max_length=50, default="2,450+")
    market_summary_text = models.TextField(blank=True)
    
    # Historical chart data
    yearly_price_history = models.JSONField(
        default=list,
        blank=True,
        help_text="e.g. [{'year': '2019', 'residential': 3200, 'commercial': 4500, 'change': 8.5}, ...]",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Market Overview - {self.city_name}"


class PriceAlertSubscription(models.Model):
    """Users subscribing to price alerts on specific locality/city (/rates-and-trends modal)."""
    email = models.EmailField()
    city_name = models.CharField(max_length=100, default="Bhubaneswar")
    locality_name = models.CharField(max_length=150, blank=True, default="All Localities")
    property_category = models.CharField(max_length=50, default="residential")
    target_price_per_sqft = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} -> {self.locality_name} (₹{self.target_price_per_sqft}/sq.ft)"


class BannerPlacement(models.TextChoices):
    HOMEPAGE_HERO = "HOMEPAGE_HERO", "Homepage Hero Slider"
    SEARCH_SIDEBAR = "SEARCH_SIDEBAR", "Search Page Sidebar"
    NEWS_TOP = "NEWS_TOP", "News & Insights Header"
    FEATURED_SECTION = "FEATURED_SECTION", "Featured Projects Strip"


class BannerPlan(models.TextChoices):
    BASIC = "BASIC", "Basic"
    PREMIUM = "PREMIUM", "Premium"
    GOLD = "GOLD", "Gold"


class BannerQueueStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active (In Top 6 Slots)"
    QUEUED = "QUEUED", "Waiting in Queue"
    EXPIRED = "EXPIRED", "Expired"
    PAUSED = "PAUSED", "Paused"


class BannerCampaign(models.Model):
    """Sponsored promo banners (/featured, addbanner)."""
    # Linked user (advertiser account)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="banner_campaigns",
        help_text="The registered user/advertiser who owns this campaign.",
    )
    # Basic Info
    title = models.CharField(max_length=150)
    advertiser_name = models.CharField(max_length=150)
    advertiser_email = models.EmailField(blank=True, default="")
    advertiser_phone = models.CharField(max_length=20, blank=True, default="")
    # Banner Media
    banner_image = models.ImageField(upload_to="content/banners/")
    target_url = models.URLField(max_length=500, blank=True)
    cta_text = models.CharField(max_length=50, default="Explore Project")
    ad_text = models.CharField(max_length=300, blank=True, default="", help_text="Short ad copy text shown on the banner.")
    alt_text = models.CharField(max_length=200, blank=True, default="", help_text="Image alt text for accessibility/SEO.")
    description = models.TextField(blank=True, default="", help_text="Detailed description of the campaign (optional).")
    # Targeting
    placement = models.CharField(
        max_length=50,
        choices=BannerPlacement.choices,
        default=BannerPlacement.HOMEPAGE_HERO,
    )
    target_city = models.CharField(max_length=100, default="All Cities")
    target_locality = models.CharField(max_length=150, blank=True, default="", help_text="Optional locality within the target city.")
    # Plan / Package & Priority
    banner_plan = models.CharField(
        max_length=20,
        choices=BannerPlan.choices,
        default=BannerPlan.BASIC,
        help_text="Advertising plan tier: Basic, Premium, or Gold.",
    )
    plan_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00,
        db_index=True,
        help_text="Price of selected plan (used for priority ranking: higher price = higher priority).",
    )
    duration_days = models.PositiveIntegerField(
        default=30,
        help_text="Total days ad stays live once activated into the 6 slots.",
    )
    # Priority Queue & Status
    queue_status = models.CharField(
        max_length=20,
        choices=BannerQueueStatus.choices,
        default=BannerQueueStatus.QUEUED,
        db_index=True,
        help_text="Current queue state: ACTIVE (in 6 slots), QUEUED, EXPIRED, PAUSED.",
    )
    activated_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when ad graduated from queue into active 6 slots.",
    )
    queue_joined_at = models.DateTimeField(
        default=timezone.now,
        help_text="Timestamp when ad was queued (used as tie-breaker for same-tier plans).",
    )
    is_pinned = models.BooleanField(
        default=False,
        help_text="If True, pins this banner to top slots on the home page.",
    )
    display_priority = models.PositiveIntegerField(
        default=0,
        help_text="Higher number gets higher display preference (0 = standard).",
    )
    # Schedule & Status
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)
    impressions_count = models.PositiveIntegerField(default=0)
    clicks_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.get_placement_display()})"


class NewsletterSubscriber(models.Model):
    """Newsletter email subscriptions."""
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    subscribed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-subscribed_at"]

    def __str__(self):
        return self.email


class ContactUsStatus(models.TextChoices):
    NEW = "new", "New"
    IN_PROGRESS = "in_progress", "In Progress"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"


class ContactUsSubmission(models.Model):
    """Buyer/visitor Contact Us form submissions sent to platform admins."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_us_submissions",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_contact_us_submissions",
    )
    name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=20)
    email = models.EmailField()
    message = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=ContactUsStatus.choices,
        default=ContactUsStatus.NEW,
    )
    admin_notes = models.TextField(blank=True, default="")
    admin_reply = models.TextField(blank=True, default="")
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.mobile}) - {self.status}"


class AdCallbackStatus(models.TextChoices):
    NEW = "new", "New"
    CONTACTED = "contacted", "Contacted"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"


class AdCallbackRequest(models.Model):
    """Separate callback request records for Advertise With Us / BannerCampaign (not merged with Property Enquiry or Chat)."""
    banner = models.ForeignKey(
        BannerCampaign,
        on_delete=models.CASCADE,
        related_name="callback_requests",
    )
    advertiser = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_ad_callbacks",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_ad_callbacks",
    )
    name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=20)
    email = models.EmailField()
    message = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=AdCallbackStatus.choices,
        default=AdCallbackStatus.NEW,
    )
    advertiser_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"AdCallback(banner={self.banner_id}, {self.name}, {self.mobile})"


class TermsAndCondition(models.Model):
    """Admin-managed Terms & Conditions displayed wherever users must accept terms."""
    heading = models.CharField(max_length=255)
    description = models.TextField()
    is_active = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "created_at", "id"]
        verbose_name = "Terms and Condition"
        verbose_name_plural = "Terms and Conditions"

    def __str__(self):
        status_label = "Active" if self.is_active else "Inactive"
        return f"{self.heading} ({status_label})"


class PropertyGuidance(models.Model):
    """Admin-managed Property Guidance cards displayed on the public Property Guidance page."""
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    subtitle = models.TextField()
    points_heading = models.CharField(max_length=120, default="THINGS TO CONSIDER")
    points = models.JSONField(default=list)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "created_at", "id"]
        verbose_name = "Property Guidance"
        verbose_name_plural = "Property Guidance"

    def generate_unique_slug(self, source_title=None):
        from django.utils.text import slugify
        base_slug = slugify(source_title if source_title is not None else self.title) or "guide"
        candidate = base_slug
        counter = 1
        while PropertyGuidance.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
            candidate = f"{base_slug}-{counter}"
            counter += 1
        return candidate

    @staticmethod
    def normalize_points(raw_points):
        """Normalize stored points (legacy strings or structured dicts) into consistent dicts."""
        normalized = []
        for item in raw_points or []:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    normalized.append({
                        "text": text,
                        "link_text": "",
                        "link_url": "",
                        "is_active": True,
                    })
            elif isinstance(item, dict):
                text = str(item.get("text") or "").strip()
                if text:
                    normalized.append({
                        "text": text,
                        "link_text": str(item.get("link_text", item.get("linkText", "")) or "").strip(),
                        "link_url": str(item.get("link_url", item.get("linkUrl", "")) or "").strip(),
                        "is_active": bool(item.get("is_active", item.get("isActive", True))),
                    })
        return normalized

    def get_active_points(self):
        """Return only active checklist points for public display."""
        return [
            {
                "text": p["text"],
                "link_text": p["link_text"],
                "link_url": p["link_url"],
            }
            for p in self.normalize_points(self.points)
            if p["is_active"]
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self.generate_unique_slug()
        super().save(*args, **kwargs)

    def __str__(self):
        status_label = "Active" if self.is_active else "Inactive"
        return f"{self.title} ({status_label})"
