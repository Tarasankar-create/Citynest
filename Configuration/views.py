from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from LoginAccess.permissions import IsPlatformAdmin

from .models import (
    AmenitiesConfig,
    FacingConfig,
    FurnishingConfig,
    HeroScrollImageConfig,
    ListingTypeConfig,
    ParkingTypeConfig,
    PossessionTypeConfig,
    PropertyTypeConfig,
    RentAgreementServiceConfig,
    UnitTypeConfig,
)
from .serializers import (
    AmenitiesConfigSerializer,
    FacingConfigSerializer,
    FurnishingConfigSerializer,
    HeroScrollImageConfigSerializer,
    ListingTypeConfigSerializer,
    ParkingTypeConfigSerializer,
    PossessionTypeConfigSerializer,
    PropertyTypeConfigSerializer,
    RentAgreementServiceConfigSerializer,
    UnitTypeConfigSerializer,
)


class BaseToggleStatusView(APIView):
    permission_classes = [IsPlatformAdmin]
    model = None
    serializer_class = None

    def post(self, request, pk):
        obj = self.model.objects.filter(pk=pk).first()
        if not obj:
            return Response({"detail": f"{self.model.__name__} not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.status = not obj.status
        obj.save(update_fields=["status"])
        return Response({
            "message": f"Status updated to {'active' if obj.status else 'inactive'}.",
            "status": obj.status,
            "data": self.serializer_class(obj).data,
        }, status=status.HTTP_200_OK)


class BaseConfigListCreateView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsPlatformAdmin()]
        return [AllowAny()]


class BaseConfigDetailView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return [IsPlatformAdmin()]
        return [AllowAny()]


# ==========================================
# 1. PROPERTY TYPES
# ==========================================
class PropertyTypeConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = PropertyTypeConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = PropertyTypeConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = PropertyTypeConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class PropertyTypeConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return PropertyTypeConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Property type not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(PropertyTypeConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Property type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = PropertyTypeConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Property type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = PropertyTypeConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Property type not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Property type deleted successfully."}, status=status.HTTP_200_OK)


class PropertyTypeConfigToggleStatusView(BaseToggleStatusView):
    model = PropertyTypeConfig
    serializer_class = PropertyTypeConfigSerializer


# ==========================================
# 2. UNIT TYPES (BHK)
# ==========================================
class UnitTypeConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = UnitTypeConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = UnitTypeConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = UnitTypeConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class UnitTypeConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return UnitTypeConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Unit type not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(UnitTypeConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Unit type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = UnitTypeConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Unit type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = UnitTypeConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Unit type not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Unit type deleted successfully."}, status=status.HTTP_200_OK)


class UnitTypeConfigToggleStatusView(BaseToggleStatusView):
    model = UnitTypeConfig
    serializer_class = UnitTypeConfigSerializer


# ==========================================
# 3. FURNISHING STATUS
# ==========================================
class FurnishingConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = FurnishingConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = FurnishingConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = FurnishingConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class FurnishingConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return FurnishingConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Furnishing type not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(FurnishingConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Furnishing type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = FurnishingConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Furnishing type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = FurnishingConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Furnishing type not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Furnishing type deleted successfully."}, status=status.HTTP_200_OK)


class FurnishingConfigToggleStatusView(BaseToggleStatusView):
    model = FurnishingConfig
    serializer_class = FurnishingConfigSerializer


# ==========================================
# 4. FACING DIRECTIONS
# ==========================================
class FacingConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = FacingConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = FacingConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = FacingConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class FacingConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return FacingConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Facing direction not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(FacingConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Facing direction not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = FacingConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Facing direction not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = FacingConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Facing direction not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Facing direction deleted successfully."}, status=status.HTTP_200_OK)


class FacingConfigToggleStatusView(BaseToggleStatusView):
    model = FacingConfig
    serializer_class = FacingConfigSerializer


# ==========================================
# 5. AMENITIES
# ==========================================
class AmenitiesConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = AmenitiesConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = AmenitiesConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = AmenitiesConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class AmenitiesConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return AmenitiesConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Amenity not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(AmenitiesConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Amenity not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = AmenitiesConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Amenity not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = AmenitiesConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Amenity not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Amenity deleted successfully."}, status=status.HTTP_200_OK)


class AmenitiesConfigToggleStatusView(BaseToggleStatusView):
    model = AmenitiesConfig
    serializer_class = AmenitiesConfigSerializer


# ==========================================
# 6. LISTING TYPES
# ==========================================
class ListingTypeConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = ListingTypeConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = ListingTypeConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = ListingTypeConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ListingTypeConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return ListingTypeConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Listing type not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(ListingTypeConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Listing type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = ListingTypeConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Listing type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = ListingTypeConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Listing type not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Listing type deleted successfully."}, status=status.HTTP_200_OK)


class ListingTypeConfigToggleStatusView(BaseToggleStatusView):
    model = ListingTypeConfig
    serializer_class = ListingTypeConfigSerializer


# ==========================================
# 7. POSSESSION STATUS
# ==========================================
class PossessionTypeConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = PossessionTypeConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = PossessionTypeConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = PossessionTypeConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class PossessionTypeConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return PossessionTypeConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Possession status not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(PossessionTypeConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Possession status not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = PossessionTypeConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Possession status not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = PossessionTypeConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Possession status not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Possession status deleted successfully."}, status=status.HTTP_200_OK)


class PossessionTypeConfigToggleStatusView(BaseToggleStatusView):
    model = PossessionTypeConfig
    serializer_class = PossessionTypeConfigSerializer


# ==========================================
# 8. PARKING TYPES
# ==========================================
class ParkingTypeConfigListCreateView(BaseConfigListCreateView):

    def get(self, request):
        qs = ParkingTypeConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = ParkingTypeConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = ParkingTypeConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ParkingTypeConfigDetailView(BaseConfigDetailView):

    def get_object(self, pk):
        return ParkingTypeConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Parking type not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(ParkingTypeConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Parking type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = ParkingTypeConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Parking type not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = ParkingTypeConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Parking type not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Parking type deleted successfully."}, status=status.HTTP_200_OK)


class ParkingTypeConfigToggleStatusView(BaseToggleStatusView):
    model = ParkingTypeConfig
    serializer_class = ParkingTypeConfigSerializer


# ==========================================
# 9. RENT AGREEMENT SERVICES
# ==========================================
class RentAgreementServiceConfigListCreateView(BaseConfigListCreateView):
    """List (public, filterable by ?status=true) or create (Admin) Rent Agreement services."""

    def get(self, request):
        qs = RentAgreementServiceConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None:
            qs = qs.filter(status=status_param.lower() == "true")
        serializer = RentAgreementServiceConfigSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = RentAgreementServiceConfigSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class RentAgreementServiceConfigDetailView(BaseConfigDetailView):
    """Retrieve (public) or update/delete (Admin) a Rent Agreement service."""

    def get_object(self, pk):
        return RentAgreementServiceConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Rent agreement service not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(RentAgreementServiceConfigSerializer(obj).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Rent agreement service not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = RentAgreementServiceConfigSerializer(obj, data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Rent agreement service not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = RentAgreementServiceConfigSerializer(obj, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Rent agreement service not found"}, status=status.HTTP_404_NOT_FOUND)
        obj.delete()
        return Response({"message": "Rent agreement service deleted successfully."}, status=status.HTTP_200_OK)


class RentAgreementServiceConfigToggleStatusView(BaseToggleStatusView):
    model = RentAgreementServiceConfig
    serializer_class = RentAgreementServiceConfigSerializer


# ==========================================
# 10. HERO SCROLL IMAGES CONFIGURATIONS
# ==========================================
class HeroScrollImageConfigListCreateView(BaseConfigListCreateView):
    """
    GET  /api/admin/configuration/hero-images/ — List all hero scroll images (optional ?status=true|false).
    POST /api/admin/configuration/hero-images/ — Upload a new hero scroll image (multipart/form-data).
    """

    def get(self, request):
        qs = HeroScrollImageConfig.objects.all()
        status_param = request.query_params.get("status")
        if status_param is not None and status_param != "":
            qs = qs.filter(status=status_param.strip().lower() in ("true", "1", "yes"))
        serializer = HeroScrollImageConfigSerializer(qs, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = HeroScrollImageConfigSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class HeroScrollImageConfigDetailView(BaseConfigDetailView):
    """
    GET/PUT/PATCH/DELETE /api/admin/configuration/hero-images/<id>/
    View, replace image / update status, or delete a hero scroll image.
    """

    def get_object(self, pk):
        return HeroScrollImageConfig.objects.filter(pk=pk).first()

    def get(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Hero scroll image not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            HeroScrollImageConfigSerializer(obj, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request, pk):
        return self._update(request, pk, partial=True)

    def _update(self, request, pk, partial):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Hero scroll image not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = HeroScrollImageConfigSerializer(
            obj, data=request.data, partial=partial, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        obj = self.get_object(pk)
        if not obj:
            return Response({"detail": "Hero scroll image not found."}, status=status.HTTP_404_NOT_FOUND)
        deleted_id = obj.id
        if obj.image:
            obj.image.delete(save=False)
        obj.delete()
        return Response(
            {
                "success": True,
                "message": "Hero scroll image deleted successfully.",
                "deleted_id": deleted_id,
            },
            status=status.HTTP_200_OK,
        )


class HeroScrollImageConfigToggleStatusView(BaseToggleStatusView):
    """
    POST/PATCH /api/admin/configuration/hero-images/<id>/toggle-status/
    Toggle active/inactive status (or set explicitly if status/is_active is supplied).
    """
    model = HeroScrollImageConfig
    serializer_class = HeroScrollImageConfigSerializer

    def post(self, request, pk):
        return self._toggle(request, pk)

    def patch(self, request, pk):
        return self._toggle(request, pk)

    def _toggle(self, request, pk):
        obj = HeroScrollImageConfig.objects.filter(pk=pk).first()
        if not obj:
            return Response({"detail": "Hero scroll image not found."}, status=status.HTTP_404_NOT_FOUND)

        if any(k in request.data for k in ("status", "is_active", "isActive")):
            raw_val = request.data.get("status", request.data.get("is_active", request.data.get("isActive")))
            if isinstance(raw_val, bool):
                obj.status = raw_val
            elif isinstance(raw_val, str):
                obj.status = raw_val.strip().lower() in ("true", "1", "yes", "active")
            else:
                obj.status = bool(raw_val)
        else:
            obj.status = not obj.status

        obj.save(update_fields=["status", "updated_at"])
        return Response(
            {
                "message": f"Status updated to {'active' if obj.status else 'inactive'}.",
                "status": obj.status,
                "data": HeroScrollImageConfigSerializer(obj, context={"request": request}).data,
            },
            status=status.HTTP_200_OK,
        )


class PublicHeroScrollImageListView(APIView):
    """
    GET /api/configuration/hero-images/active/
    Public endpoint returning only active hero section horizontal scroll images.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        qs = HeroScrollImageConfig.objects.filter(status=True)
        serializer = HeroScrollImageConfigSerializer(qs, many=True, context={"request": request})
        return Response(
            {
                "count": qs.count(),
                "results": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


# ==========================================
# 11. MASTER CONFIGURATION SUMMARY
# ==========================================
class ConfigurationSummaryView(APIView):
    """
    GET /api/property/config/summary/ or /api/admin/configuration/summary/
    Returns all configuration categories in a single request for fast frontend hydration.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({
            "property_types": PropertyTypeConfigSerializer(PropertyTypeConfig.objects.all(), many=True).data,
            "unit_types": UnitTypeConfigSerializer(UnitTypeConfig.objects.all(), many=True).data,
            "furnishings": FurnishingConfigSerializer(FurnishingConfig.objects.all(), many=True).data,
            "facings": FacingConfigSerializer(FacingConfig.objects.all(), many=True).data,
            "amenities": AmenitiesConfigSerializer(AmenitiesConfig.objects.all(), many=True).data,
            "listing_types": ListingTypeConfigSerializer(ListingTypeConfig.objects.all(), many=True).data,
            "possession_types": PossessionTypeConfigSerializer(PossessionTypeConfig.objects.all(), many=True).data,
            "parking_types": ParkingTypeConfigSerializer(ParkingTypeConfig.objects.all(), many=True).data,
            "rent_agreement_services": RentAgreementServiceConfigSerializer(
                RentAgreementServiceConfig.objects.all(), many=True
            ).data,
            "hero_images": HeroScrollImageConfigSerializer(
                HeroScrollImageConfig.objects.filter(status=True),
                many=True,
                context={"request": request},
            ).data,
        })
