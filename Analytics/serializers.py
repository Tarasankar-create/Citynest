from rest_framework import serializers
from .models import DailyAnalyticsSnapshot


class DailyAnalyticsSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyAnalyticsSnapshot
        fields = "__all__"


class AdminKPISummarySerializer(serializers.Serializer):
    total_listings = serializers.IntegerField()
    active_listings = serializers.IntegerField()
    new_enquiries = serializers.IntegerField()
    total_monthly_revenue = serializers.FloatField()
    formatted_monthly_revenue = serializers.CharField()
    revenue_breakdown = serializers.DictField()
    active_agents = serializers.IntegerField()
    conversion_rate_percentage = serializers.FloatField()
    property_distribution = serializers.DictField()
    recent_transactions = serializers.ListField()


class MonthlyRevenueChartPointSerializer(serializers.Serializer):
    month = serializers.CharField()
    subscriptions = serializers.FloatField()
    featured_ads = serializers.FloatField()
    vas_services = serializers.FloatField()
    commissions = serializers.FloatField()
    total = serializers.FloatField()


class CityPerformanceSerializer(serializers.Serializer):
    city = serializers.CharField()
    listings_count = serializers.IntegerField()
    active_leads = serializers.IntegerField()
    total_volume_inr = serializers.FloatField()
    formatted_volume = serializers.CharField()


class OwnerDashboardSerializer(serializers.Serializer):
    owner = serializers.DictField(required=False)
    verification_banner = serializers.DictField(required=False)
    kpis = serializers.DictField(required=False)
    active_listings = serializers.IntegerField()
    total_listings = serializers.IntegerField(required=False)
    total_advertisements = serializers.IntegerField(required=False)
    active_advertisements = serializers.IntegerField(required=False)
    total_ads = serializers.IntegerField(required=False)
    active_ads = serializers.IntegerField(required=False)
    total_advertise_posted = serializers.IntegerField(required=False)
    total_views = serializers.IntegerField()
    total_enquiries = serializers.IntegerField()
    contact_reveals = serializers.IntegerField()
    shortlists_count = serializers.IntegerField()
    expiring_soon = serializers.IntegerField(required=False)
    subscription_usage_percentage = serializers.FloatField()
    subscription = serializers.DictField(required=False)
    chart = serializers.DictField(required=False)
    top_performing_listing = serializers.DictField(required=False, allow_null=True)
    alerts = serializers.ListField(required=False)
    recent_enquiries = serializers.ListField()
    my_properties = serializers.ListField(required=False)


class BuyerDashboardSerializer(serializers.Serializer):
    properties_viewed = serializers.IntegerField()
    total_advertisements = serializers.IntegerField(required=False)
    active_advertisements = serializers.IntegerField(required=False)
    total_ads = serializers.IntegerField(required=False)
    active_ads = serializers.IntegerField(required=False)
    total_advertise_posted = serializers.IntegerField(required=False)
    enquiries_made = serializers.IntegerField()
    shortlisted_count = serializers.IntegerField()
    contact_credits_used = serializers.IntegerField()
    contact_credits_remaining = serializers.IntegerField()
    current_plan_name = serializers.CharField()
    recent_enquiries = serializers.ListField()


class CityNestAgentDashboardSerializer(serializers.Serializer):
    agent_type = serializers.CharField()
    role_display = serializers.CharField()
    agent_id = serializers.CharField()
    agent_name = serializers.CharField()
    verification_banner = serializers.DictField()
    total_assigned_listings = serializers.IntegerField()
    active_assigned_listings = serializers.IntegerField()
    pending_verifications = serializers.IntegerField()
    completed_verifications = serializers.IntegerField()
    assigned_inspections = serializers.IntegerField()
    completed_inspections = serializers.IntegerField()
    pending_inspections = serializers.IntegerField()
    today_inspections = serializers.IntegerField()
    deals_closed = serializers.IntegerField()
    total_commission_earned = serializers.FloatField()
    formatted_commission_earned = serializers.CharField()
    pending_payout = serializers.FloatField()
    formatted_pending_payout = serializers.CharField()
    paid_payout = serializers.FloatField()
    formatted_paid_payout = serializers.CharField()
    performance_chart = serializers.ListField()
    # Backward compatibility fields
    total_listings = serializers.IntegerField(required=False)
    active_listings = serializers.IntegerField(required=False)
    total_advertisements = serializers.IntegerField(required=False)
    active_advertisements = serializers.IntegerField(required=False)
    total_ads = serializers.IntegerField(required=False)
    active_ads = serializers.IntegerField(required=False)
    total_advertise_posted = serializers.IntegerField(required=False)
    total_views = serializers.IntegerField(required=False)
    contact_reveals = serializers.IntegerField(required=False)


class BuilderAgentDashboardSerializer(serializers.Serializer):
    agent_type = serializers.CharField()
    role_display = serializers.CharField()
    agent_id = serializers.CharField()
    agent_name = serializers.CharField()
    agency_name = serializers.CharField(allow_blank=True, required=False)
    verification_banner = serializers.DictField()
    total_listings = serializers.IntegerField()
    active_listings = serializers.IntegerField()
    pending_approval_listings = serializers.IntegerField()
    featured_listings = serializers.IntegerField()
    sold_or_rented_listings = serializers.IntegerField()
    total_views = serializers.IntegerField()
    total_enquiries = serializers.IntegerField()
    unread_enquiries = serializers.IntegerField()
    contact_reveals = serializers.IntegerField()
    deals_closed = serializers.IntegerField()
    total_sales_volume = serializers.FloatField()
    formatted_sales_volume = serializers.CharField()
    assigned_inspections = serializers.IntegerField()
    total_advertisements = serializers.IntegerField(required=False)
    active_advertisements = serializers.IntegerField(required=False)
    total_ads = serializers.IntegerField(required=False)
    active_ads = serializers.IntegerField(required=False)
    total_advertise_posted = serializers.IntegerField(required=False)
    subscription = serializers.DictField()
    performance_chart = serializers.ListField()


class AgentDashboardSerializer(serializers.Serializer):
    agent_type = serializers.CharField(required=False)
    role_display = serializers.CharField(required=False)
    agent_id = serializers.CharField(required=False)
    agent_name = serializers.CharField(required=False)
    agency_name = serializers.CharField(allow_blank=True, required=False)
    verification_banner = serializers.DictField(required=False)
    total_listings = serializers.IntegerField()
    active_listings = serializers.IntegerField()
    total_views = serializers.IntegerField(required=False)
    contact_reveals = serializers.IntegerField(required=False)
    assigned_inspections = serializers.IntegerField(required=False)
    deals_closed = serializers.IntegerField(required=False)
    total_commission_earned = serializers.FloatField(required=False)
    formatted_commission_earned = serializers.CharField(required=False)
    total_sales_volume = serializers.FloatField(required=False)
    formatted_sales_volume = serializers.CharField(required=False)
    total_advertisements = serializers.IntegerField(required=False)
    active_advertisements = serializers.IntegerField(required=False)
    total_ads = serializers.IntegerField(required=False)
    active_ads = serializers.IntegerField(required=False)
    total_advertise_posted = serializers.IntegerField(required=False)
    subscription = serializers.DictField(required=False)
    performance_chart = serializers.ListField(required=False)


class BuilderDashboardSerializer(serializers.Serializer):
    total_projects = serializers.IntegerField()
    total_advertisements = serializers.IntegerField(required=False)
    active_advertisements = serializers.IntegerField(required=False)
    total_ads = serializers.IntegerField(required=False)
    active_ads = serializers.IntegerField(required=False)
    total_advertise_posted = serializers.IntegerField(required=False)
    active_projects = serializers.IntegerField()
    pending_approval_projects = serializers.IntegerField()
    draft_projects = serializers.IntegerField()
    total_units = serializers.IntegerField()
    active_units = serializers.IntegerField()
    unit_inventory = serializers.DictField()
    total_enquiries = serializers.IntegerField()
    total_revenue = serializers.FloatField()
    formatted_revenue = serializers.CharField()
    conversion_rate_percentage = serializers.FloatField()
    performance_chart = serializers.ListField()



# -------------------------------------------------------------------------
# Property Price Insights Dashboard Serializers (4-Card Market Analytics)
# -------------------------------------------------------------------------

class PriceTrendCardSerializer(serializers.Serializer):
    headline = serializers.CharField()
    city = serializers.CharField()
    history = serializers.ListField()


class AskingPriceCardSerializer(serializers.Serializer):
    headline = serializers.CharField()
    total_listings = serializers.IntegerField()
    median_price_per_sqft = serializers.FloatField()
    formatted_median_price = serializers.CharField()
    distribution = serializers.ListField()


class GovtRegistrationsCardSerializer(serializers.Serializer):
    headline = serializers.CharField()
    period_label = serializers.CharField()
    sales_transactions = serializers.IntegerField()
    formatted_sales_transactions = serializers.CharField()
    gross_sales_value_cr = serializers.FloatField()
    formatted_gross_sales_value = serializers.CharField()
    registered_rate_per_sqft = serializers.FloatField()
    formatted_registered_rate = serializers.CharField()


class MicromarketItemSerializer(serializers.Serializer):
    name = serializers.CharField()
    slug = serializers.CharField(required=False, allow_blank=True)
    search_url = serializers.CharField(required=False, allow_blank=True)
    active_listings_count = serializers.IntegerField(required=False, default=0)
    price_per_sqft = serializers.FloatField()
    formatted_price = serializers.CharField()
    bar_percentage = serializers.IntegerField()


class MicromarketCardSerializer(serializers.Serializer):
    headline = serializers.CharField()
    city = serializers.CharField()
    items = MicromarketItemSerializer(many=True)


class PropertyPriceInsightsResponseSerializer(serializers.Serializer):
    city = serializers.CharField()
    state = serializers.CharField()
    available_cities = serializers.ListField(child=serializers.CharField())
    last_updated = serializers.DateTimeField()
    card_1_price_trend = PriceTrendCardSerializer()
    card_2_asking_price = AskingPriceCardSerializer()
    card_3_govt_registrations = GovtRegistrationsCardSerializer()
    card_4_micromarkets = MicromarketCardSerializer()
    disclaimer = serializers.CharField()
