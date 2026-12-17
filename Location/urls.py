from django.urls import path
from .views import (
    CityListCreateView,
    CityDetailView,
    CityImageUploadView,
    CityGalleryView,
    CityGalleryImageDeleteView,
    LocalityListCreateView,
    LocalityDetailView,
    LocalityImageUploadView,
    LocalityGalleryView,
    LocalityGalleryImageDeleteView,
    AutoLocationDiscoveryView,
    NearbyPlacesCardView,
)

urlpatterns = [
    # ── Live Location & Places Auto-Discovery ───────────────
    path("auto-detect/", AutoLocationDiscoveryView.as_view(), name="location-auto-detect"),
    path("auto-discover/", AutoLocationDiscoveryView.as_view(), name="location-auto-discover"),
    path("nearby-places/", NearbyPlacesCardView.as_view(), name="nearby-places-cards"),

    # ── Cities ──────────────────────────────────────────────
    path("cities/", CityListCreateView.as_view(), name="city-list-create"),
    path("cities/<int:pk>/", CityDetailView.as_view(), name="city-detail"),

    # City cover image upload / delete
    path("cities/<int:pk>/image/", CityImageUploadView.as_view(), name="city-image-upload"),
    path("cities/<int:pk>/upload-image/", CityImageUploadView.as_view(), name="city-image-upload-alias"),

    # City gallery: upload multiple / list images
    path("cities/<int:pk>/gallery/", CityGalleryView.as_view(), name="city-gallery"),
    # City gallery: delete a single image
    path("cities/<int:pk>/gallery/<int:image_id>/", CityGalleryImageDeleteView.as_view(), name="city-gallery-image-delete"),

    # ── Localities ──────────────────────────────────────────
    path("localities/", LocalityListCreateView.as_view(), name="locality-list-create"),
    path("localities/<int:pk>/", LocalityDetailView.as_view(), name="locality-detail"),

    # Locality cover image upload / delete
    path("localities/<int:pk>/image/", LocalityImageUploadView.as_view(), name="locality-image-upload"),
    path("localities/<int:pk>/upload-image/", LocalityImageUploadView.as_view(), name="locality-image-upload-alias"),

    # Locality gallery: upload multiple / list images
    path("localities/<int:pk>/gallery/", LocalityGalleryView.as_view(), name="locality-gallery"),
    # Locality gallery: delete a single image
    path("localities/<int:pk>/gallery/<int:image_id>/", LocalityGalleryImageDeleteView.as_view(), name="locality-gallery-image-delete"),
]
