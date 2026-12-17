from django.urls import path

from .views import (
    AmenitiesConfigDetailView,
    AmenitiesConfigListCreateView,
    AmenitiesConfigToggleStatusView,
    ConfigurationSummaryView,
    FacingConfigDetailView,
    FacingConfigListCreateView,
    FacingConfigToggleStatusView,
    FurnishingConfigDetailView,
    FurnishingConfigListCreateView,
    FurnishingConfigToggleStatusView,
    HeroScrollImageConfigDetailView,
    HeroScrollImageConfigListCreateView,
    HeroScrollImageConfigToggleStatusView,
    ListingTypeConfigDetailView,
    ListingTypeConfigListCreateView,
    ListingTypeConfigToggleStatusView,
    ParkingTypeConfigDetailView,
    ParkingTypeConfigListCreateView,
    ParkingTypeConfigToggleStatusView,
    PossessionTypeConfigDetailView,
    PossessionTypeConfigListCreateView,
    PossessionTypeConfigToggleStatusView,
    PropertyTypeConfigDetailView,
    PropertyTypeConfigListCreateView,
    PropertyTypeConfigToggleStatusView,
    PublicHeroScrollImageListView,
    RentAgreementServiceConfigDetailView,
    RentAgreementServiceConfigListCreateView,
    RentAgreementServiceConfigToggleStatusView,
    UnitTypeConfigDetailView,
    UnitTypeConfigListCreateView,
    UnitTypeConfigToggleStatusView,
)

urlpatterns = [
    # Master Configuration Summary
    path("summary/", ConfigurationSummaryView.as_view(), name="config-summary"),

    # 1. Property Type Configurations
    path("property-types/", PropertyTypeConfigListCreateView.as_view(), name="property-type-list-create"),
    path("property-types/<int:pk>/", PropertyTypeConfigDetailView.as_view(), name="property-type-detail"),
    path("property-types/<int:pk>/toggle-status/", PropertyTypeConfigToggleStatusView.as_view(), name="property-type-toggle"),

    # 2. Unit Type Configurations (with bhk-types alias)
    path("unit-types/", UnitTypeConfigListCreateView.as_view(), name="unit-type-list-create"),
    path("unit-types/<int:pk>/", UnitTypeConfigDetailView.as_view(), name="unit-type-detail"),
    path("unit-types/<int:pk>/toggle-status/", UnitTypeConfigToggleStatusView.as_view(), name="unit-type-toggle"),
    path("bhk-types/", UnitTypeConfigListCreateView.as_view(), name="bhk-type-list-create"),
    path("bhk-types/<int:pk>/", UnitTypeConfigDetailView.as_view(), name="bhk-type-detail"),
    path("bhk-types/<int:pk>/toggle-status/", UnitTypeConfigToggleStatusView.as_view(), name="bhk-type-toggle"),

    # 3. Furnishing Configurations (with furnishing alias)
    path("furnishings/", FurnishingConfigListCreateView.as_view(), name="furnishing-list-create"),
    path("furnishings/<int:pk>/", FurnishingConfigDetailView.as_view(), name="furnishing-detail"),
    path("furnishings/<int:pk>/toggle-status/", FurnishingConfigToggleStatusView.as_view(), name="furnishing-toggle"),
    path("furnishing/", FurnishingConfigListCreateView.as_view(), name="furnishing-alias-list-create"),
    path("furnishing/<int:pk>/", FurnishingConfigDetailView.as_view(), name="furnishing-alias-detail"),
    path("furnishing/<int:pk>/toggle-status/", FurnishingConfigToggleStatusView.as_view(), name="furnishing-alias-toggle"),

    # 4. Facing Configurations (with facing-direction alias)
    path("facings/", FacingConfigListCreateView.as_view(), name="facing-list-create"),
    path("facings/<int:pk>/", FacingConfigDetailView.as_view(), name="facing-detail"),
    path("facings/<int:pk>/toggle-status/", FacingConfigToggleStatusView.as_view(), name="facing-toggle"),
    path("facing-direction/", FacingConfigListCreateView.as_view(), name="facing-direction-list-create"),
    path("facing-direction/<int:pk>/", FacingConfigDetailView.as_view(), name="facing-direction-detail"),
    path("facing-direction/<int:pk>/toggle-status/", FacingConfigToggleStatusView.as_view(), name="facing-direction-toggle"),

    # 5. Amenities Configurations
    path("amenities/", AmenitiesConfigListCreateView.as_view(), name="amenity-list-create"),
    path("amenities/<int:pk>/", AmenitiesConfigDetailView.as_view(), name="amenity-detail"),
    path("amenities/<int:pk>/toggle-status/", AmenitiesConfigToggleStatusView.as_view(), name="amenity-toggle"),

    # 6. Listing Type Configurations
    path("listing-types/", ListingTypeConfigListCreateView.as_view(), name="listing-type-list-create"),
    path("listing-types/<int:pk>/", ListingTypeConfigDetailView.as_view(), name="listing-type-detail"),
    path("listing-types/<int:pk>/toggle-status/", ListingTypeConfigToggleStatusView.as_view(), name="listing-type-toggle"),

    # 7. Possession Type Configurations (with possession-status alias)
    path("possession-types/", PossessionTypeConfigListCreateView.as_view(), name="possession-type-list-create"),
    path("possession-types/<int:pk>/", PossessionTypeConfigDetailView.as_view(), name="possession-type-detail"),
    path("possession-types/<int:pk>/toggle-status/", PossessionTypeConfigToggleStatusView.as_view(), name="possession-type-toggle"),
    path("possession-status/", PossessionTypeConfigListCreateView.as_view(), name="possession-status-list-create"),
    path("possession-status/<int:pk>/", PossessionTypeConfigDetailView.as_view(), name="possession-status-detail"),
    path("possession-status/<int:pk>/toggle-status/", PossessionTypeConfigToggleStatusView.as_view(), name="possession-status-toggle"),

    # 8. Parking Type Configurations (with parking-type alias)
    path("parking-types/", ParkingTypeConfigListCreateView.as_view(), name="parking-type-list-create"),
    path("parking-types/<int:pk>/", ParkingTypeConfigDetailView.as_view(), name="parking-type-detail"),
    path("parking-types/<int:pk>/toggle-status/", ParkingTypeConfigToggleStatusView.as_view(), name="parking-type-toggle"),
    path("parking-type/", ParkingTypeConfigListCreateView.as_view(), name="parking-type-alias-list-create"),
    path("parking-type/<int:pk>/", ParkingTypeConfigDetailView.as_view(), name="parking-type-alias-detail"),
    path("parking-type/<int:pk>/toggle-status/", ParkingTypeConfigToggleStatusView.as_view(), name="parking-type-alias-toggle"),

    # 9. Rent Agreement Service Configurations
    path("rent-agreement-services/", RentAgreementServiceConfigListCreateView.as_view(), name="rent-agreement-service-list-create"),
    path("rent-agreement-services/<int:pk>/", RentAgreementServiceConfigDetailView.as_view(), name="rent-agreement-service-detail"),
    path("rent-agreement-services/<int:pk>/toggle-status/", RentAgreementServiceConfigToggleStatusView.as_view(), name="rent-agreement-service-toggle"),

    # 10. Hero Section Horizontal Scroll Image Configurations
    path("hero-images/", HeroScrollImageConfigListCreateView.as_view(), name="hero-image-list-create"),
    path("hero-images/active/", PublicHeroScrollImageListView.as_view(), name="hero-image-active-list"),
    path("hero-images/<int:pk>/", HeroScrollImageConfigDetailView.as_view(), name="hero-image-detail"),
    path("hero-images/<int:pk>/toggle-status/", HeroScrollImageConfigToggleStatusView.as_view(), name="hero-image-toggle"),
]
