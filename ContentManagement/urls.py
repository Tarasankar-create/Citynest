from django.urls import path
from .views import (
    ActiveBannerListView,
    AdminAdCallbackListView,
    AdminBannerDetailView,
    AdminBannerImageUploadView,
    AdminBannerListCreateView,
    AdminBannerSlotsConfigView,
    AdminContactUsDetailView,
    AdminContactUsListView,
    AdminContactUsResolveView,
    AdminNewsArticleDetailView,
    AdminNewsArticleListCreateView,
    AdminPropertyGuidanceDetailView,
    AdminPropertyGuidanceListCreateView,
    AdminPropertyGuidanceToggleStatusView,
    AdminTermsAndConditionDetailView,
    AdminTermsAndConditionListCreateView,
    AdminTermsAndConditionToggleStatusView,
    AdvertiserAdCallbackDetailView,
    AdvertiserAdCallbackListView,
    BannerAdEnquiryView,
    BannerCalendarAvailabilityView,
    BannerCallbackRequestCreateView,
    BannerCheckoutHoldView,
    BannerClickView,
    BannerImpressionView,
    BuyerContactUsHistoryView,
    BuyerContactUsReopenView,
    ContactUsSubmitView,
    HotTopicListView,
    NewsletterSubscribeView,
    PriceAlertCreateView,
    PublicBannerDetailView,
    PublicNewsArticleDetailView,
    PublicNewsArticleListView,
    PublicPropertyGuidanceListView,
    PublicTermsAndConditionListView,
    RatesAndTrendsDashboardView,
)

urlpatterns = [
    # Public News & Articles
    path("news/", PublicNewsArticleListView.as_view(), name="news-list"),
    path("news/<str:identifier>/", PublicNewsArticleDetailView.as_view(), name="news-detail"),

    # Public Hot Topics
    path("hot-topics/", HotTopicListView.as_view(), name="hot-topics-list"),

    # Admin Content Management APIs (/api/content/admin/...)
    path("admin/articles/", AdminNewsArticleListCreateView.as_view(), name="admin-articles-list-create"),
    path("admin/articles/<str:identifier>/", AdminNewsArticleDetailView.as_view(), name="admin-articles-detail"),

    # Admin Banner Campaign CRUD
    path("admin/banners/slots/", AdminBannerSlotsConfigView.as_view(), name="admin-banners-slots-config"),
    path("admin/banners/", AdminBannerListCreateView.as_view(), name="admin-banners-list-create"),
    path("admin/banners/<int:banner_id>/", AdminBannerDetailView.as_view(), name="admin-banners-detail"),
    path("admin/banners/<int:banner_id>/upload-image/", AdminBannerImageUploadView.as_view(), name="admin-banners-upload-image"),

    # Rates & Trends Engine
    path("rates-and-trends/", RatesAndTrendsDashboardView.as_view(), name="rates-and-trends-dashboard"),
    path("price-alerts/", PriceAlertCreateView.as_view(), name="price-alerts-create"),

    # Public Banner Ad Campaigns & User's My Banners
    path("banners/active/", ActiveBannerListView.as_view(), name="banners-active"),
    path("banners/calendar-availability/", BannerCalendarAvailabilityView.as_view(), name="banners-calendar-availability"),
    path("banners/calendar/", BannerCalendarAvailabilityView.as_view(), name="banners-calendar-alias"),
    path("banners/checkout-hold/", BannerCheckoutHoldView.as_view(), name="banners-checkout-hold"),
    path("banners/my/", AdminBannerListCreateView.as_view(), name="banners-my"),
    path("banners/my-banners/", AdminBannerListCreateView.as_view(), name="banners-my-list"),
    path("banners/<int:banner_id>/", AdminBannerDetailView.as_view(), name="banners-detail-user"),
    path("banners/<int:banner_id>/click/", BannerClickView.as_view(), name="banner-click"),
    path("banners/<int:banner_id>/impression/", BannerImpressionView.as_view(), name="banner-impression"),
    path("banners/<int:banner_id>/enquiry/", BannerAdEnquiryView.as_view(), name="banner-enquiry"),
    path("banners/<int:banner_id>/request-callback/", BannerCallbackRequestCreateView.as_view(), name="banner-request-callback"),

    # Dedicated Public Ad Detail, Click & Callback routes (/api/content/ads/...)
    path("ads/<int:banner_id>/", PublicBannerDetailView.as_view(), name="ad-detail-public"),
    path("ads/<int:banner_id>/click/", BannerClickView.as_view(), name="ad-click"),
    path("ads/<int:banner_id>/impression/", BannerImpressionView.as_view(), name="ad-impression"),
    path("ads/<int:banner_id>/enquiry/", BannerAdEnquiryView.as_view(), name="ad-enquiry"),
    path("ads/<int:banner_id>/request-callback/", BannerCallbackRequestCreateView.as_view(), name="ad-request-callback"),

    # Dedicated Advertise With Us Callback Management (separate from Property Enquiries & Chat)
    path("advertise/callbacks/", AdvertiserAdCallbackListView.as_view(), name="advertise-callbacks-list"),
    path("advertise/callbacks/<int:pk>/", AdvertiserAdCallbackDetailView.as_view(), name="advertise-callbacks-detail"),
    path("admin/ad-callbacks/", AdminAdCallbackListView.as_view(), name="admin-ad-callbacks-list"),

    # Newsletter
    path("newsletter/subscribe/", NewsletterSubscribeView.as_view(), name="newsletter-subscribe"),
    path("newsletter/", NewsletterSubscribeView.as_view(), name="newsletter"),
    path("news/subscribe/", NewsletterSubscribeView.as_view(), name="news-subscribe"),
    path("subscribe/", NewsletterSubscribeView.as_view(), name="subscribe"),

    # Contact Us (Buyer/Public submit, Buyer history + Admin inbox & resolve)
    path("contact-us/", ContactUsSubmitView.as_view(), name="contact-us-submit"),
    path("contact-us/history/", BuyerContactUsHistoryView.as_view(), name="contact-us-history"),
    path("contact-us/my/", BuyerContactUsHistoryView.as_view(), name="contact-us-my"),
    path("contact-us/<int:pk>/reopen/", BuyerContactUsReopenView.as_view(), name="contact-us-reopen"),
    path("admin/contact-us/", AdminContactUsListView.as_view(), name="admin-contact-us-list"),
    path("admin/contact-us/<int:pk>/", AdminContactUsDetailView.as_view(), name="admin-contact-us-detail"),
    path("admin/contact-us/<int:pk>/resolve/", AdminContactUsResolveView.as_view(), name="admin-contact-us-resolve"),

    # Terms & Conditions (Admin CRUD + Toggle Status + Public Active List)
    path("admin/terms-and-conditions/", AdminTermsAndConditionListCreateView.as_view(), name="admin-terms-list-create"),
    path("admin/terms-and-conditions/<int:pk>/", AdminTermsAndConditionDetailView.as_view(), name="admin-terms-detail"),
    path("admin/terms-and-conditions/<int:pk>/toggle-status/", AdminTermsAndConditionToggleStatusView.as_view(), name="admin-terms-toggle-status"),
    path("terms-and-conditions/", PublicTermsAndConditionListView.as_view(), name="public-terms-list"),

    # Property Guidance (Admin CRUD + Toggle Status + Public Active List)
    path("admin/property-guidance/", AdminPropertyGuidanceListCreateView.as_view(), name="admin-property-guidance-list-create"),
    path("admin/property-guidance/<int:pk>/", AdminPropertyGuidanceDetailView.as_view(), name="admin-property-guidance-detail"),
    path("admin/property-guidance/<int:pk>/toggle-status/", AdminPropertyGuidanceToggleStatusView.as_view(), name="admin-property-guidance-toggle-status"),
    path("property-guidance/", PublicPropertyGuidanceListView.as_view(), name="public-property-guidance-list"),
]
