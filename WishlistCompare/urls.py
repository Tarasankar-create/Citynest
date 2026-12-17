from django.urls import path
from .views import (
    ComparisonRemovePropertyView,
    ComparisonShareView,
    ComparisonView,
    SharedComparisonView,
    WishlistDeleteView,
    WishlistListCreateView,
    WishlistToggleView,
)

urlpatterns = [
    # Wishlist Endpoints
    path("wishlist/", WishlistListCreateView.as_view(), name="wishlist-list-create"),
    path("wishlist/toggle/<str:listing_id>/", WishlistToggleView.as_view(), name="wishlist-toggle"),
    path("wishlist/<str:listing_id>/", WishlistDeleteView.as_view(), name="wishlist-delete"),

    # Property Comparison Matrix Endpoints
    path("compare/", ComparisonView.as_view(), name="compare-matrix"),
    path("compare/share/", ComparisonShareView.as_view(), name="compare-share"),
    path("compare/shared/<uuid:share_uuid>/", SharedComparisonView.as_view(), name="compare-shared-view"),
    path("compare/<str:listing_id>/", ComparisonRemovePropertyView.as_view(), name="compare-remove-property"),
]
