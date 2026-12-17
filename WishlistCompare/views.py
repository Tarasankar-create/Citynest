from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ComparisonList, Wishlist
from .serializers import (
    ComparisonMatrixSerializer,
    WishlistPropertyCardSerializer,
    WishlistSerializer,
)
from Listings.models import PropertyListing


class WishlistListCreateView(APIView):
    """
    GET /api/wishlist/ — List all saved properties for logged-in user.
    POST /api/wishlist/ — Add listing to wishlist.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Wishlist.objects.filter(user=request.user).select_related(
            "listing",
        ).prefetch_related("listing__media_files")

        # Sorting
        sort_param = request.query_params.get("sort", "newest")
        if sort_param == "oldest":
            qs = qs.order_by("created_at")
        elif sort_param == "price_low":
            qs = qs.order_by("listing__property_price")
        elif sort_param == "price_high":
            qs = qs.order_by("-listing__property_price")
        else:
            qs = qs.order_by("-created_at")

        items = [item.listing for item in qs]
        # Attach wishlist entry for addedDate
        for idx, item in enumerate(items):
            setattr(item, "_wishlist_entry", qs[idx])

        serializer = WishlistPropertyCardSerializer(items, many=True, context={"request": request})
        return Response({
            "total_count": len(items),
            "results": serializer.data,
        })

    def post(self, request):
        listing_id = request.data.get("listing_id") or request.data.get("property_id")
        if not listing_id:
            return Response({"detail": "listing_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        listing = PropertyListing.objects.filter(
            Q(id=listing_id if str(listing_id).isdigit() else None) | Q(listing_id=listing_id)
        ).first()

        if not listing:
            return Response({"detail": "Property listing not found."}, status=status.HTTP_404_NOT_FOUND)

        wishlist_item, created = Wishlist.objects.get_or_create(user=request.user, listing=listing)
        total_count = Wishlist.objects.filter(user=request.user).count()

        return Response({
            "message": f"{listing.listing_title} added to wishlist successfully!",
            "is_in_wishlist": True,
            "wishlist_count": total_count,
        }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class WishlistToggleView(APIView):
    """
    POST /api/wishlist/toggle/<listing_id>/
    1-click toggle add / remove property from wishlist.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, listing_id):
        listing = PropertyListing.objects.filter(
            Q(id=listing_id if str(listing_id).isdigit() else None) | Q(listing_id=listing_id)
        ).first()

        if not listing:
            return Response({"detail": "Property listing not found."}, status=status.HTTP_404_NOT_FOUND)

        existing = Wishlist.objects.filter(user=request.user, listing=listing).first()
        if existing:
            existing.delete()
            is_in_wishlist = False
            msg = f"{listing.listing_title} removed from wishlist"
        else:
            Wishlist.objects.create(user=request.user, listing=listing)
            is_in_wishlist = True
            msg = f"{listing.listing_title} added to wishlist successfully!"

        total_count = Wishlist.objects.filter(user=request.user).count()
        return Response({
            "message": msg,
            "is_in_wishlist": is_in_wishlist,
            "wishlist_count": total_count,
        })


class WishlistDeleteView(APIView):
    """DELETE /api/wishlist/<listing_id>/ — Remove property from wishlist."""
    permission_classes = [IsAuthenticated]

    def delete(self, request, listing_id):
        listing = PropertyListing.objects.filter(
            Q(id=listing_id if str(listing_id).isdigit() else None) | Q(listing_id=listing_id)
        ).first()

        if not listing:
            return Response({"detail": "Property listing not found."}, status=status.HTTP_404_NOT_FOUND)

        Wishlist.objects.filter(user=request.user, listing=listing).delete()
        total_count = Wishlist.objects.filter(user=request.user).count()

        return Response({
            "message": f"{listing.listing_title} removed from wishlist",
            "is_in_wishlist": False,
            "wishlist_count": total_count,
        })


def get_or_create_comparison_set(request):
    """Helper to get or create ComparisonList for user or guest."""
    if request.user.is_authenticated:
        comp, _ = ComparisonList.objects.get_or_create(user=request.user)
        return comp
    
    session_key = request.session.session_key
    if not session_key:
        request.session.create()
        session_key = request.session.session_key
    comp, _ = ComparisonList.objects.get_or_create(session_key=session_key)
    return comp


class ComparisonView(APIView):
    """
    GET /api/compare/ — Retrieve current comparison matrix.
    POST /api/compare/ — Add property to comparison (max 4).
    DELETE /api/compare/ — Clear all properties from comparison.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        comp = get_or_create_comparison_set(request)
        serializer = ComparisonMatrixSerializer(comp, context={"request": request})
        return Response(serializer.data)

    def post(self, request):
        comp = get_or_create_comparison_set(request)
        listing_id = request.data.get("listing_id") or request.data.get("property_id")

        if not listing_id:
            return Response({"detail": "listing_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        listing = PropertyListing.objects.filter(
            Q(id=listing_id if str(listing_id).isdigit() else None) | Q(listing_id=listing_id)
        ).first()

        if not listing:
            return Response({"detail": "Property listing not found."}, status=status.HTTP_404_NOT_FOUND)

        if comp.listings.filter(id=listing.id).exists():
            return Response({
                "message": f"{listing.listing_title} is already in your comparison list.",
                "data": ComparisonMatrixSerializer(comp, context={"request": request}).data,
            }, status=status.HTTP_200_OK)

        if comp.listings.count() >= 4:
            return Response({
                "detail": "Maximum 4 properties can be compared at a time. Please remove one first."
            }, status=status.HTTP_400_BAD_REQUEST)

        comp.listings.add(listing)
        return Response({
            "message": f"{listing.listing_title} added to comparison list.",
            "data": ComparisonMatrixSerializer(comp, context={"request": request}).data,
        }, status=status.HTTP_201_CREATED)

    def delete(self, request):
        comp = get_or_create_comparison_set(request)
        comp.listings.clear()
        return Response({
            "message": "Comparison list cleared successfully.",
            "data": ComparisonMatrixSerializer(comp, context={"request": request}).data,
        })


class ComparisonRemovePropertyView(APIView):
    """DELETE /api/compare/<listing_id>/ — Remove single property from comparison."""
    permission_classes = [AllowAny]

    def delete(self, request, listing_id):
        comp = get_or_create_comparison_set(request)
        listing = PropertyListing.objects.filter(
            Q(id=listing_id if str(listing_id).isdigit() else None) | Q(listing_id=listing_id)
        ).first()

        if not listing:
            return Response({"detail": "Property listing not found."}, status=status.HTTP_404_NOT_FOUND)

        comp.listings.remove(listing)
        return Response({
            "message": f"{listing.listing_title} removed from comparison.",
            "data": ComparisonMatrixSerializer(comp, context={"request": request}).data,
        })


class ComparisonShareView(APIView):
    """POST /api/compare/share/ — Generate shareable comparison link."""
    permission_classes = [AllowAny]

    def post(self, request):
        comp = get_or_create_comparison_set(request)
        serializer = ComparisonMatrixSerializer(comp, context={"request": request})
        return Response({
            "message": "Share link generated successfully.",
            "share_uuid": str(comp.share_uuid),
            "share_url": serializer.data["share_url"],
            "total_properties": comp.listings.count(),
        })


class SharedComparisonView(APIView):
    """GET /api/compare/shared/<share_uuid>/ — Public view for shared comparisons."""
    permission_classes = [AllowAny]

    def get(self, request, share_uuid):
        comp = ComparisonList.objects.filter(share_uuid=share_uuid).first()
        if not comp:
            return Response({"detail": "Shared comparison not found or expired."}, status=status.HTTP_404_NOT_FOUND)

        serializer = ComparisonMatrixSerializer(comp, context={"request": request})
        return Response(serializer.data)
