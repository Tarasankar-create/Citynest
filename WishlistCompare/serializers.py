from decimal import Decimal
from rest_framework import serializers
from .models import ComparisonList, Wishlist
from Listings.models import PropertyListing


def format_inr_price(price):
    if not price:
        return "₹0"
    num = float(price)
    if num >= 10000000:
        return f"₹{num / 10000000:.2f} Cr"
    if num >= 100000:
        return f"₹{num / 100000:.2f} L"
    return f"₹{num:,.0f}"


class WishlistPropertyCardSerializer(serializers.ModelSerializer):
    """Formats property card data matching the React frontend (/wishlist)."""
    title = serializers.CharField(source="listing_title")
    image = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    psf = serializers.SerializerMethodField()
    badge = serializers.SerializerMethodField()
    bhk = serializers.SerializerMethodField()
    sqft = serializers.SerializerMethodField()
    locality = serializers.SerializerMethodField()
    city = serializers.SerializerMethodField()
    amenities = serializers.SerializerMethodField()
    added_date = serializers.SerializerMethodField()

    class Meta:
        model = PropertyListing
        fields = [
            "id",
            "listing_id",
            "title",
            "image",
            "price",
            "psf",
            "badge",
            "bhk",
            "sqft",
            "locality",
            "city",
            "amenities",
            "added_date",
        ]

    def get_image(self, obj):
        first_media = obj.media_files.first()
        if first_media and first_media.image:
            request = self.context.get("request")
            return request.build_absolute_uri(first_media.image.url) if request else first_media.image.url
        return "https://images.unsplash.com/photo-1545324418-cc1a3fa10c00?auto=format&fit=crop&w=800&q=80"

    def get_price(self, obj):
        return format_inr_price(obj.property_price)

    def get_psf(self, obj):
        area_str = str(obj.builtup_area or obj.carpet_area or 0).split()[0]
        try:
            area = float(area_str)
        except ValueError:
            area = 0.0
        if area > 0 and obj.property_price:
            price_per_sqft = float(obj.property_price) / area
            return f"₹{price_per_sqft:,.0f}/sq.ft"
        return "₹0/sq.ft"

    def get_badge(self, obj):
        return (obj.listing_type or "FOR SALE").upper()

    def get_bhk(self, obj):
        return obj.noof_bhk or "2 BHK"

    def get_sqft(self, obj):
        area_str = str(obj.builtup_area or obj.carpet_area or 1200).split()[0]
        try:
            return int(float(area_str))
        except ValueError:
            return 1200

    def get_locality(self, obj):
        return obj.locality or (obj.full_address or "Prime Location")

    def get_city(self, obj):
        return obj.city or "Bhubaneswar"

    def get_amenities(self, obj):
        if isinstance(obj.amenities, list):
            return obj.amenities[:5]
        return []

    def get_added_date(self, obj):
        wishlist_item = getattr(obj, "_wishlist_entry", None)
        if wishlist_item:
            return wishlist_item.created_at.isoformat()
        return obj.created_at.isoformat()


class WishlistSerializer(serializers.ModelSerializer):
    property = serializers.SerializerMethodField()

    class Meta:
        model = Wishlist
        fields = ["id", "property", "created_at"]

    def get_property(self, obj):
        setattr(obj.listing, "_wishlist_entry", obj)
        return WishlistPropertyCardSerializer(obj.listing, context=self.context).data


class ComparisonPropertyDetailSerializer(serializers.ModelSerializer):
    """Deep comparison specs matching /properties/compare matrix table."""
    title = serializers.CharField(source="listing_title")
    image = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    psf = serializers.SerializerMethodField()
    price_numeric = serializers.SerializerMethodField()
    badge = serializers.SerializerMethodField()
    bhk = serializers.SerializerMethodField()
    sqft = serializers.SerializerMethodField()
    locality = serializers.SerializerMethodField()
    city = serializers.SerializerMethodField()
    furnish = serializers.SerializerMethodField()
    facing = serializers.SerializerMethodField()
    agent = serializers.SerializerMethodField()
    age = serializers.SerializerMethodField()
    floor = serializers.SerializerMethodField()
    amenities = serializers.SerializerMethodField()

    class Meta:
        model = PropertyListing
        fields = [
            "id",
            "listing_id",
            "title",
            "image",
            "price",
            "psf",
            "price_numeric",
            "badge",
            "bhk",
            "sqft",
            "locality",
            "city",
            "furnish",
            "facing",
            "agent",
            "age",
            "floor",
            "amenities",
        ]

    def get_image(self, obj):
        first_media = obj.media_files.first()
        if first_media and first_media.image:
            request = self.context.get("request")
            return request.build_absolute_uri(first_media.image.url) if request else first_media.image.url
        return "https://images.unsplash.com/photo-1545324418-cc1a3fa10c00?auto=format&fit=crop&w=800&q=80"

    def get_price(self, obj):
        return format_inr_price(obj.property_price)

    def get_psf(self, obj):
        area_str = str(obj.builtup_area or obj.carpet_area or 0).split()[0]
        try:
            area = float(area_str)
        except ValueError:
            area = 0.0
        if area > 0 and obj.property_price:
            return f"₹{float(obj.property_price) / area:,.0f}/sq.ft"
        return "—"

    def get_price_numeric(self, obj):
        return float(obj.property_price) if obj.property_price else 0.0

    def get_badge(self, obj):
        return obj.listing_type or "Listed"

    def get_bhk(self, obj):
        return obj.noof_bhk or "2 BHK"

    def get_sqft(self, obj):
        area_str = str(obj.builtup_area or obj.carpet_area or 0).split()[0]
        try:
            return int(float(area_str))
        except ValueError:
            return 0

    def get_locality(self, obj):
        return obj.locality or (obj.full_address or "Prime Area")

    def get_city(self, obj):
        return obj.city or "Bhubaneswar"

    def get_furnish(self, obj):
        return obj.furnishing or "Unfurnished"

    def get_facing(self, obj):
        return obj.facing_direction or "East"

    def get_agent(self, obj):
        if obj.assigned_agent:
            return obj.assigned_agent.name or "CityNest Verified Agent"
        return "Owner Direct"

    def get_age(self, obj):
        return obj.property_age or obj.possession_status or "Ready to Move"

    def get_floor(self, obj):
        if obj.floor_number:
            return f"{obj.floor_number} of {obj.total_floors or 10} Floors"
        return "—"

    def get_amenities(self, obj):
        return obj.amenities if isinstance(obj.amenities, list) else []


class ComparisonMatrixSerializer(serializers.ModelSerializer):
    properties = serializers.SerializerMethodField()
    share_url = serializers.SerializerMethodField()
    total_selected = serializers.SerializerMethodField()
    max_allowed = serializers.SerializerMethodField()

    class Meta:
        model = ComparisonList
        fields = [
            "id",
            "share_uuid",
            "share_url",
            "total_selected",
            "max_allowed",
            "properties",
            "updated_at",
        ]

    def get_properties(self, obj):
        listings = obj.listings.select_related("assigned_agent").prefetch_related("media_files").all()
        return ComparisonPropertyDetailSerializer(listings, many=True, context=self.context).data

    def get_share_url(self, obj):
        request = self.context.get("request")
        base = request.build_absolute_uri("/").rstrip("/") if request else "https://citynest-ohvg.onrender.com"
        return f"{base}/properties/compare?share={obj.share_uuid}"

    def get_total_selected(self, obj):
        return obj.listings.count()

    def get_max_allowed(self, obj):
        return 4
