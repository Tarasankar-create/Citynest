from django.db.models import Q
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import City, CityImage, Locality, LocalityImage
from .serializers import (
    CityListSerializer,
    CityDetailSerializer,
    CityCreateUpdateSerializer,
    CityImageSerializer,
    CityImageUploadSerializer,
    CityCoverImageUploadSerializer,
    LocalitySerializer,
    LocalityCreateUpdateSerializer,
    LocalityImageSerializer,
    LocalityImageUploadSerializer,
    LocalityCoverImageUploadSerializer,
)


def is_admin_user(user):
    """Check if the requesting user has administrative privileges."""
    return bool(
        user
        and user.is_authenticated
        and (
            getattr(user, "is_admin", False)
            or getattr(user, "is_superuser", False)
            or getattr(user, "is_staff", False)
            or str(getattr(user, "role", "")).upper() == "ADMIN"
        )
    )


# ═══════════════════════════ CITY VIEWS ═══════════════════════════

class CityListCreateView(APIView):
    """
    GET:  Public — list all active cities for search dropdowns.
    POST: Admin only — add a new city.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        qs = City.objects.prefetch_related("localities", "gallery_images").all()

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")
        else:
            if not is_admin_user(request.user):
                qs = qs.filter(is_active=True)

        state = request.query_params.get("state")
        if state:
            qs = qs.filter(state__iexact=state)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(state__icontains=search))

        qs = qs.order_by("name")

        # Optional pagination support
        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param or page_size_param:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size_query_param = "page_size"
            if page_size_param:
                try:
                    paginator.page_size = max(1, min(int(page_size_param), 100))
                except (ValueError, TypeError):
                    paginator.page_size = 20
            else:
                paginator.page_size = 20
            paginated_qs = paginator.paginate_queryset(qs, request)
            serializer = CityListSerializer(paginated_qs, many=True, context={"request": request})
            return paginator.get_paginated_response(serializer.data)

        return Response(CityListSerializer(qs, many=True, context={"request": request}).data)

    def post(self, request):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = CityCreateUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        city = serializer.save()
        return Response(CityDetailSerializer(city, context={"request": request}).data, status=status.HTTP_201_CREATED)


class CityDetailView(APIView):
    """
    GET:         Public — retrieve city details with localities + gallery.
    PUT/PATCH:   Admin only — update city info or cover image.
    DELETE:      Admin only — delete city.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return [IsAuthenticated()]
        return [AllowAny()]

    def _get_city(self, pk):
        return City.objects.prefetch_related("localities", "gallery_images").filter(pk=pk).first()

    def get(self, request, pk):
        city = self._get_city(pk)
        if not city:
            return Response({"detail": "City not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(CityDetailSerializer(city, context={"request": request}).data)

    def patch(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        city = self._get_city(pk)
        if not city:
            return Response({"detail": "City not found."}, status=status.HTTP_404_NOT_FOUND)

        old_image = city.image
        serializer = CityCreateUpdateSerializer(city, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # If a new image file is being uploaded, clean up the previous file on disk
        if "image" in serializer.validated_data and serializer.validated_data["image"] and old_image:
            try:
                old_image.delete(save=False)
            except Exception:
                pass

        serializer.save()
        city.refresh_from_db()
        return Response(CityDetailSerializer(city, context={"request": request}).data)

    def put(self, request, pk):
        """Allow PUT updates (delegating to partial update for frontend form compatibility)."""
        return self.patch(request, pk)

    def delete(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        city = self._get_city(pk)
        if not city:
            return Response({"detail": "City not found."}, status=status.HTTP_404_NOT_FOUND)

        # Clean up physical cover image file
        if city.image:
            try:
                city.image.delete(save=False)
            except Exception:
                pass

        # Clean up physical gallery image files
        for gal in city.gallery_images.all():
            if gal.image:
                try:
                    gal.image.delete(save=False)
                except Exception:
                    pass

        city.delete()
        return Response({"message": "City deleted successfully."}, status=status.HTTP_200_OK)


class CityImageUploadView(APIView):
    """
    Dedicated endpoint to upload or delete the primary cover image of a City.
    POST:   Admin only — upload/replace cover image.
    DELETE: Admin only — remove cover image.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_city(self, pk):
        return City.objects.filter(pk=pk).first()

    def post(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        city = self._get_city(pk)
        if not city:
            return Response({"detail": "City not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = CityCoverImageUploadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        if city.image:
            try:
                city.image.delete(save=False)
            except Exception:
                pass

        city.image = serializer.validated_data["image"]
        city.save(update_fields=["image", "updated_at"])
        city.refresh_from_db()

        return Response({
            "message": "City cover image updated successfully.",
            "city": CityDetailSerializer(city, context={"request": request}).data,
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        city = self._get_city(pk)
        if not city:
            return Response({"detail": "City not found."}, status=status.HTTP_404_NOT_FOUND)

        if city.image:
            try:
                city.image.delete(save=False)
            except Exception:
                pass
            city.image = None
            city.save(update_fields=["image", "updated_at"])

        return Response({"message": "City cover image removed successfully."}, status=status.HTTP_200_OK)


class CityGalleryView(APIView):
    """
    POST: Admin — upload one or multiple images to a city gallery.
          Send as multipart/form-data with field name 'images', 'image', or 'file'.
    GET:  Public — list all gallery images of a city.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def _get_city(self, pk):
        return City.objects.filter(pk=pk).first()

    def get(self, request, pk):
        city = self._get_city(pk)
        if not city:
            return Response({"detail": "City not found."}, status=status.HTTP_404_NOT_FOUND)
        images = city.gallery_images.all()
        return Response(CityImageSerializer(images, many=True, context={"request": request}).data)

    def post(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        city = self._get_city(pk)
        if not city:
            return Response({"detail": "City not found."}, status=status.HTTP_404_NOT_FOUND)

        # Accept multiple files under 'images', 'image', 'files', 'file', 'photos'
        files = []
        for key in ["images", "image", "files", "file", "photos"]:
            extracted = request.FILES.getlist(key)
            if extracted:
                files.extend(extracted)

        if not files and request.FILES:
            for f in request.FILES.values():
                if f not in files:
                    files.append(f)

        if not files:
            return Response({"detail": "No images provided. Send files under 'images' or 'image'."}, status=status.HTTP_400_BAD_REQUEST)

        created = []
        errors = []
        for idx, file in enumerate(files):
            caption = request.data.get(f"caption_{idx}", "") or request.data.get("caption", "")
            try:
                order_raw = request.data.get(f"order_{idx}", idx)
                order = int(order_raw) if order_raw is not None and str(order_raw).strip() != "" else idx
            except (ValueError, TypeError):
                order = idx
            serializer = CityImageUploadSerializer(data={"image": file, "caption": caption, "order": order})
            if serializer.is_valid():
                img = serializer.save(city=city)
                created.append(CityImageSerializer(img, context={"request": request}).data)
            else:
                errors.append({"file": file.name, "errors": serializer.errors})

        return Response({
            "uploaded": created,
            "failed": errors,
            "total_uploaded": len(created),
        }, status=status.HTTP_201_CREATED if created else status.HTTP_400_BAD_REQUEST)


class CityGalleryImageDeleteView(APIView):
    """
    DELETE: Admin — remove a single gallery image by its ID.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk, image_id):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        img = CityImage.objects.filter(pk=image_id, city_id=pk).first()
        if not img:
            return Response({"detail": "Image not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            img.image.delete(save=False)
        except Exception:
            pass
        img.delete()
        return Response({"message": "Image deleted successfully."}, status=status.HTTP_200_OK)


# ═══════════════════════════ LOCALITY VIEWS ═══════════════════════════

class LocalityListCreateView(APIView):
    """
    GET:  Public — list localities (filterable by city, pincode, search).
    POST: Admin only — add a new locality under a city.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def get(self, request):
        city_name = request.query_params.get("city")
        city_id = request.query_params.get("city_id")
        source = request.query_params.get("source", "").lower()

        if city_id and not city_name:
            matched_city = City.objects.filter(pk=city_id).first()
            if matched_city:
                city_name = matched_city.name

        # Dynamic Live API Locality Discovery (Zero DB Reliance)
        if city_name and source != "db":
            from .services.live_location_engine import fetch_city_localities_live
            live_localities = fetch_city_localities_live(city_name)

            # Seamlessly merge any custom active localities from DB if present
            db_localities = Locality.objects.filter(city__name__iexact=city_name, is_active=True)
            seen_names = {l["name"].strip().lower() for l in live_localities}
            for dbloc in db_localities:
                if dbloc.name.strip().lower() not in seen_names:
                    seen_names.add(dbloc.name.strip().lower())
                    live_localities.append({
                        "id": dbloc.id,
                        "name": dbloc.name,
                        "city_name": dbloc.city.name if dbloc.city else city_name,
                        "type": "neighbourhood",
                        "latitude": float(dbloc.latitude) if dbloc.latitude else None,
                        "longitude": float(dbloc.longitude) if dbloc.longitude else None,
                        "distance_from_center_km": 0.0,
                        "slug": dbloc.slug,
                        "is_active": dbloc.is_active,
                    })

            search = request.query_params.get("search", "").strip().lower()
            if search:
                live_localities = [
                    loc for loc in live_localities
                    if search in loc.get("name", "").lower()
                ]

            # Consistent alphabetical ordering across live and DB merged results
            live_localities.sort(key=lambda loc: loc.get("name", "").strip().lower())

            page_param = request.query_params.get("page")
            page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
            if page_param or page_size_param:
                try:
                    page_size = max(1, min(int(page_size_param), 100)) if page_size_param else 20
                except (ValueError, TypeError):
                    page_size = 20
                try:
                    page_num = max(1, int(page_param)) if page_param else 1
                except (ValueError, TypeError):
                    page_num = 1

                total_count = len(live_localities)
                start_idx = (page_num - 1) * page_size
                end_idx = start_idx + page_size
                results = live_localities[start_idx:end_idx]

                base_url = request.build_absolute_uri(request.path)
                next_url = f"{base_url}?page={page_num + 1}&page_size={page_size}" if end_idx < total_count else None
                prev_url = f"{base_url}?page={page_num - 1}&page_size={page_size}" if page_num > 1 else None

                return Response({
                    "count": total_count,
                    "next": next_url,
                    "previous": prev_url,
                    "results": results,
                }, status=status.HTTP_200_OK)

            return Response(live_localities, status=status.HTTP_200_OK)

        # Fallback / Admin listing from database models
        qs = Locality.objects.select_related("city").prefetch_related("gallery_images").all()

        if city_name:
            qs = qs.filter(city__name__iexact=city_name)

        if city_id:
            qs = qs.filter(city_id=city_id)

        pincode = request.query_params.get("pincode")
        if pincode:
            qs = qs.filter(pincode=pincode)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(city__name__icontains=search) | Q(pincode__icontains=search))

        is_active = request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")
        else:
            if not is_admin_user(request.user):
                qs = qs.filter(is_active=True)

        qs = qs.order_by("name")

        # Optional pagination support
        page_param = request.query_params.get("page")
        page_size_param = request.query_params.get("page_size") or request.query_params.get("limit")
        if page_param or page_size_param:
            from rest_framework.pagination import PageNumberPagination
            paginator = PageNumberPagination()
            paginator.page_size_query_param = "page_size"
            if page_size_param:
                try:
                    paginator.page_size = max(1, min(int(page_size_param), 100))
                except (ValueError, TypeError):
                    paginator.page_size = 20
            else:
                paginator.page_size = 20
            paginated_qs = paginator.paginate_queryset(qs, request)
            serializer = LocalitySerializer(paginated_qs, many=True, context={"request": request})
            return paginator.get_paginated_response(serializer.data)

        return Response(LocalitySerializer(qs, many=True, context={"request": request}).data)

    def post(self, request):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = LocalityCreateUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        locality = serializer.save()
        return Response(LocalitySerializer(locality, context={"request": request}).data, status=status.HTTP_201_CREATED)


class LocalityDetailView(APIView):
    """
    GET:         Public — retrieve single locality with gallery.
    PUT/PATCH:   Admin only — update locality or cover image.
    DELETE:      Admin only — delete locality.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return [IsAuthenticated()]
        return [AllowAny()]

    def _get_locality(self, pk):
        return Locality.objects.select_related("city").prefetch_related("gallery_images").filter(pk=pk).first()

    def get(self, request, pk):
        locality = self._get_locality(pk)
        if not locality:
            return Response({"detail": "Locality not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(LocalitySerializer(locality, context={"request": request}).data)

    def patch(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        locality = self._get_locality(pk)
        if not locality:
            return Response({"detail": "Locality not found."}, status=status.HTTP_404_NOT_FOUND)

        old_image = locality.image
        serializer = LocalityCreateUpdateSerializer(locality, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # If a new image file is being uploaded, clean up the previous file on disk
        if "image" in serializer.validated_data and serializer.validated_data["image"] and old_image:
            try:
                old_image.delete(save=False)
            except Exception:
                pass

        serializer.save()
        locality.refresh_from_db()
        return Response(LocalitySerializer(locality, context={"request": request}).data)

    def put(self, request, pk):
        """Allow PUT updates (delegating to partial update for frontend form compatibility)."""
        return self.patch(request, pk)

    def delete(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        locality = self._get_locality(pk)
        if not locality:
            return Response({"detail": "Locality not found."}, status=status.HTTP_404_NOT_FOUND)

        # Clean up physical cover image file
        if locality.image:
            try:
                locality.image.delete(save=False)
            except Exception:
                pass

        # Clean up physical gallery image files
        for gal in locality.gallery_images.all():
            if gal.image:
                try:
                    gal.image.delete(save=False)
                except Exception:
                    pass

        locality.delete()
        return Response({"message": "Locality deleted successfully."}, status=status.HTTP_200_OK)


class LocalityImageUploadView(APIView):
    """
    Dedicated endpoint to upload or delete the primary cover image of a Locality.
    POST:   Admin only — upload/replace cover image (multipart/form-data under 'image', 'file', 'locality_image', etc.).
    DELETE: Admin only — remove cover image.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_locality(self, pk):
        return Locality.objects.select_related("city").filter(pk=pk).first()

    def post(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        locality = self._get_locality(pk)
        if not locality:
            return Response({"detail": "Locality not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = LocalityCoverImageUploadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Delete previous image from storage if it exists
        if locality.image:
            try:
                locality.image.delete(save=False)
            except Exception:
                pass

        locality.image = serializer.validated_data["image"]
        locality.save(update_fields=["image", "updated_at"])
        locality.refresh_from_db()

        return Response({
            "message": "Locality cover image updated successfully.",
            "locality": LocalitySerializer(locality, context={"request": request}).data,
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        locality = self._get_locality(pk)
        if not locality:
            return Response({"detail": "Locality not found."}, status=status.HTTP_404_NOT_FOUND)

        if locality.image:
            try:
                locality.image.delete(save=False)
            except Exception:
                pass
            locality.image = None
            locality.save(update_fields=["image", "updated_at"])

        return Response({"message": "Locality cover image removed successfully."}, status=status.HTTP_200_OK)


class LocalityGalleryView(APIView):
    """
    POST: Admin — upload one or multiple images to a locality gallery.
          Send as multipart/form-data with field name 'images', 'image', or 'file'.
    GET:  Public — list all gallery images of a locality.
    """
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated()]
        return [AllowAny()]

    def _get_locality(self, pk):
        return Locality.objects.filter(pk=pk).first()

    def get(self, request, pk):
        locality = self._get_locality(pk)
        if not locality:
            return Response({"detail": "Locality not found."}, status=status.HTTP_404_NOT_FOUND)
        images = locality.gallery_images.all()
        return Response(LocalityImageSerializer(images, many=True, context={"request": request}).data)

    def post(self, request, pk):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        locality = self._get_locality(pk)
        if not locality:
            return Response({"detail": "Locality not found."}, status=status.HTTP_404_NOT_FOUND)

        # Accept multiple files under 'images', 'image', 'files', 'file', 'photos'
        files = []
        for key in ["images", "image", "files", "file", "photos"]:
            extracted = request.FILES.getlist(key)
            if extracted:
                files.extend(extracted)

        if not files and request.FILES:
            for f in request.FILES.values():
                if f not in files:
                    files.append(f)

        if not files:
            return Response({"detail": "No images provided. Send files under 'images' or 'image'."}, status=status.HTTP_400_BAD_REQUEST)

        created = []
        errors = []
        for idx, file in enumerate(files):
            caption = request.data.get(f"caption_{idx}", "") or request.data.get("caption", "")
            try:
                order_raw = request.data.get(f"order_{idx}", idx)
                order = int(order_raw) if order_raw is not None and str(order_raw).strip() != "" else idx
            except (ValueError, TypeError):
                order = idx
            serializer = LocalityImageUploadSerializer(data={"image": file, "caption": caption, "order": order})
            if serializer.is_valid():
                img = serializer.save(locality=locality)
                created.append(LocalityImageSerializer(img, context={"request": request}).data)
            else:
                errors.append({"file": file.name, "errors": serializer.errors})

        return Response({
            "uploaded": created,
            "failed": errors,
            "total_uploaded": len(created),
        }, status=status.HTTP_201_CREATED if created else status.HTTP_400_BAD_REQUEST)


class LocalityGalleryImageDeleteView(APIView):
    """
    DELETE: Admin — remove a single gallery image by its ID.
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk, image_id):
        if not is_admin_user(request.user):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)

        img = LocalityImage.objects.filter(pk=image_id, locality_id=pk).first()
        if not img:
            return Response({"detail": "Image not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            img.image.delete(save=False)
        except Exception:
            pass
        img.delete()
        return Response({"message": "Image deleted successfully."}, status=status.HTTP_200_OK)


# ═════════════════════════ LIVE DISCOVERY VIEWS ═════════════════════════

class AutoLocationDiscoveryView(APIView):
    """
    GET: Public — Automatically detects user city, fetches its constituent
    localities dynamically (bypassing mock database tables), and returns
    nearby famous places cards with live photos and encyclopedic descriptions.
    
    Query Parameters:
      - lat (float, optional): User latitude (from browser navigator.geolocation)
      - lon (float, optional): User longitude
      - radius (int, optional): Radius in km (default 10)
      - category (string, optional): 'all', 'worship', 'healthcare', 'education', 'attraction'
    """
    permission_classes = [AllowAny]

    def get(self, request):
        lat_raw = request.query_params.get("lat")
        lon_raw = request.query_params.get("lon")
        city = request.query_params.get("city", "").strip()
        radius_raw = request.query_params.get("radius", "10")
        category = request.query_params.get("category", "all").strip().lower()

        lat = None
        lon = None
        if lat_raw is not None or lon_raw is not None:
            if lat_raw is None or lon_raw is None:
                return Response(
                    {"status": "error", "message": "Both latitude ('lat') and longitude ('lon') must be provided."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                lat = float(lat_raw)
                lon = float(lon_raw)
            except (ValueError, TypeError):
                return Response(
                    {"status": "error", "message": "Invalid latitude or longitude values."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
                return Response(
                    {"status": "error", "message": "Coordinates out of bounds. Latitude must be between -90 and 90, and longitude between -180 and 180."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            radius = int(radius_raw)
            if radius <= 0 or radius > 100:
                radius = 10
        except (ValueError, TypeError):
            radius = 10

        from .services.live_location_engine import get_live_discovery_payload

        payload = get_live_discovery_payload(
            lat=lat,
            lon=lon,
            city=city,
            radius_km=radius,
            category_filter=category,
        )
        return Response(payload, status=status.HTTP_200_OK)


class NearbyPlacesCardView(APIView):
    """
    GET: Public — Fetches nearby landmark cards (temples, tourist attractions,
    hospitals, universities) with real photos, descriptions, and Google Maps directions.
    
    Query Parameters:
      - lat (float, optional): Latitude
      - lon (float, optional): Longitude
      - city (string, optional): City name
      - radius (float, optional): Radius in km (default 10)
      - category (string, optional): 'worship', 'healthcare', 'education', 'attraction', 'all'
    """
    permission_classes = [AllowAny]

    def get(self, request):
        lat_raw = request.query_params.get("lat")
        lon_raw = request.query_params.get("lon")
        city = request.query_params.get("city", "").strip()
        radius_raw = request.query_params.get("radius", "10")
        category = request.query_params.get("category", "all").strip().lower()

        from django.conf import settings
        from .services.live_location_engine import (
            fetch_nearby_places_live,
            reverse_geocode_live,
            resolve_city_coordinates,
            clean_city_name,
        )

        default_coords = getattr(
            settings,
            "DEFAULT_CITY_COORDINATES",
            {"latitude": 20.2961, "longitude": 85.8245, "city": "Bhubaneswar"},
        )

        lat = None
        lon = None
        if lat_raw is not None or lon_raw is not None:
            if lat_raw is None or lon_raw is None:
                return Response(
                    {"status": "error", "message": "Both latitude ('lat') and longitude ('lon') must be provided."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                parsed_lat = float(lat_raw)
                parsed_lon = float(lon_raw)
            except (ValueError, TypeError):
                return Response(
                    {"status": "error", "message": "Invalid latitude or longitude values."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not (-90.0 <= parsed_lat <= 90.0) or not (-180.0 <= parsed_lon <= 180.0):
                return Response(
                    {"status": "error", "message": "Coordinates out of bounds. Latitude must be between -90 and 90, and longitude between -180 and 180."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            lat = parsed_lat
            lon = parsed_lon

        try:
            radius = float(radius_raw)
        except (ValueError, TypeError):
            radius = 10.0

        # If coordinates were not passed directly via GPS, resolve from the requested city
        if lat is None or lon is None:
            if city:
                resolved = resolve_city_coordinates(city)
                if resolved:
                    lat = float(resolved["lat"])
                    lon = float(resolved["lon"])
                    city = resolved["name"]
            if lat is None or lon is None:
                lat = float(default_coords.get("latitude", 20.2961))
                lon = float(default_coords.get("longitude", 85.8245))

        if not city:
            rev = reverse_geocode_live(lat, lon)
            city = clean_city_name(rev.get("city") or default_coords.get("city", "Bhubaneswar")).title()

        places = fetch_nearby_places_live(
            lat=lat,
            lon=lon,
            city_name=city,
            radius_km=radius,
            category_filter=category,
        )

        return Response({
            "status": "success",
            "city": city,
            "coordinates": {"latitude": lat, "longitude": lon},
            "radius_km": radius,
            "category": category,
            "total_places": len(places),
            "places": places,
        }, status=status.HTTP_200_OK)
