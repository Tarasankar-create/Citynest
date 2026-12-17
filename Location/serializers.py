from rest_framework import serializers
from django.core.files.uploadedfile import UploadedFile
from .models import City, CityImage, Locality, LocalityImage


# ─────────────────────────── City Image ───────────────────────────

class CityImageSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = CityImage
        fields = ["id", "image", "image_url", "caption", "order", "uploaded_at"]
        read_only_fields = ["id", "uploaded_at"]

    def get_image_url(self, obj):
        if obj.image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None


class CityImageUploadSerializer(serializers.ModelSerializer):
    """Used for POST to upload one or more images to a city gallery."""
    image = serializers.ImageField(required=False)

    class Meta:
        model = CityImage
        fields = ["image", "caption", "order"]

    def to_internal_value(self, data):
        if hasattr(data, "dict"):
            mutable_data = {k: data.get(k) for k in data}
        elif isinstance(data, dict):
            mutable_data = data.copy()
        else:
            return super().to_internal_value(data)

        if "image" not in mutable_data or not mutable_data["image"]:
            for alias in ["file", "photo", "gallery_image"]:
                if alias in mutable_data and mutable_data[alias]:
                    mutable_data["image"] = mutable_data[alias]
                    break
        return super().to_internal_value(mutable_data)

    def validate_image(self, value):
        if value and isinstance(value, UploadedFile):
            if value.size > 10 * 1024 * 1024:
                raise serializers.ValidationError("Image file size cannot exceed 10MB.")
        return value


class CityCoverImageUploadSerializer(serializers.Serializer):
    """Used for dedicated cover image upload endpoint for City."""
    image = serializers.ImageField(required=False)

    def to_internal_value(self, data):
        if hasattr(data, "dict"):
            mutable_data = {k: data.get(k) for k in data}
        elif isinstance(data, dict):
            mutable_data = data.copy()
        else:
            return super().to_internal_value(data)

        if "image" not in mutable_data or not mutable_data["image"]:
            for alias in ["city_image", "cityImage", "cover_image", "coverImage", "file", "photo"]:
                if alias in mutable_data and mutable_data[alias]:
                    mutable_data["image"] = mutable_data[alias]
                    break
        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        if "image" not in attrs or not attrs["image"]:
            raise serializers.ValidationError({"image": "An image file is required."})
        val = attrs["image"]
        if isinstance(val, UploadedFile) and val.size > 10 * 1024 * 1024:
            raise serializers.ValidationError({"image": "Image file size cannot exceed 10MB."})
        return attrs


# ─────────────────────────── Locality Image ───────────────────────────

class LocalityImageSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = LocalityImage
        fields = ["id", "image", "image_url", "caption", "order", "uploaded_at"]
        read_only_fields = ["id", "uploaded_at"]

    def get_image_url(self, obj):
        if obj.image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None


class LocalityImageUploadSerializer(serializers.ModelSerializer):
    """Used for POST to upload one or more images to a locality gallery."""
    image = serializers.ImageField(required=False)

    class Meta:
        model = LocalityImage
        fields = ["image", "caption", "order"]

    def to_internal_value(self, data):
        if hasattr(data, "dict"):
            mutable_data = {k: data.get(k) for k in data}
        elif isinstance(data, dict):
            mutable_data = data.copy()
        else:
            return super().to_internal_value(data)

        if "image" not in mutable_data or not mutable_data["image"]:
            for alias in ["file", "photo", "gallery_image"]:
                if alias in mutable_data and mutable_data[alias]:
                    mutable_data["image"] = mutable_data[alias]
                    break
        return super().to_internal_value(mutable_data)

    def validate_image(self, value):
        if value and isinstance(value, UploadedFile):
            if value.size > 10 * 1024 * 1024:
                raise serializers.ValidationError("Image file size cannot exceed 10MB.")
        return value


class LocalityCoverImageUploadSerializer(serializers.Serializer):
    """Used for dedicated cover image upload endpoint for Locality."""
    image = serializers.ImageField(required=False)

    def to_internal_value(self, data):
        if hasattr(data, "dict"):
            mutable_data = {k: data.get(k) for k in data}
        elif isinstance(data, dict):
            mutable_data = data.copy()
        else:
            return super().to_internal_value(data)

        if "image" not in mutable_data or not mutable_data["image"]:
            for alias in ["locality_image", "localityImage", "cover_image", "coverImage", "file", "photo"]:
                if alias in mutable_data and mutable_data[alias]:
                    mutable_data["image"] = mutable_data[alias]
                    break
        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        if "image" not in attrs or not attrs["image"]:
            raise serializers.ValidationError({"image": "An image file is required."})
        val = attrs["image"]
        if isinstance(val, UploadedFile) and val.size > 10 * 1024 * 1024:
            raise serializers.ValidationError({"image": "Image file size cannot exceed 10MB."})
        return attrs


# ─────────────────────────── Locality ───────────────────────────

class LocalitySerializer(serializers.ModelSerializer):
    city_name = serializers.CharField(source="city.name", read_only=True)
    city_state = serializers.CharField(source="city.state", read_only=True)
    image_url = serializers.SerializerMethodField()
    gallery = serializers.SerializerMethodField()

    class Meta:
        model = Locality
        fields = [
            "id",
            "city",
            "city_name",
            "city_state",
            "name",
            "slug",
            "pincode",
            "latitude",
            "longitude",
            "image",
            "image_url",
            "gallery",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]

    def get_image_url(self, obj):
        """Return the absolute URL for the primary cover image."""
        if obj.image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None

    def get_gallery(self, obj):
        """Return all additional gallery images."""
        images = obj.gallery_images.all()
        return LocalityImageSerializer(images, many=True, context=self.context).data


class LocalityCreateUpdateSerializer(serializers.ModelSerializer):
    city = serializers.PrimaryKeyRelatedField(
        queryset=City.objects.all(),
        required=False,
    )
    image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Locality
        fields = ["city", "name", "pincode", "latitude", "longitude", "image", "is_active"]

    def to_internal_value(self, data):
        if hasattr(data, "dict"):
            mutable_data = {k: data.get(k) for k in data}
        elif isinstance(data, dict):
            mutable_data = data.copy()
        else:
            return super().to_internal_value(data)

        # 1. Normalize city aliases: city_id, cityId, city object, or city name
        raw_city = mutable_data.get("city")
        if raw_city is None:
            raw_city = mutable_data.get("city_id") or mutable_data.get("cityId") or mutable_data.get("cityName") or mutable_data.get("city_name")

        if isinstance(raw_city, dict):
            raw_city = raw_city.get("id") or raw_city.get("pk")

        if isinstance(raw_city, str) and not raw_city.isdigit():
            matched_city = City.objects.filter(name__iexact=raw_city.strip()).first()
            if matched_city:
                raw_city = matched_city.pk

        if raw_city is not None and str(raw_city).strip() != "":
            mutable_data["city"] = raw_city

        # 2. Check for image aliases: locality_image, localityImage, cover_image, coverImage, file, photo
        if "image" not in mutable_data or not mutable_data["image"]:
            for alias in ["locality_image", "localityImage", "cover_image", "coverImage", "file", "photo"]:
                if alias in mutable_data and mutable_data[alias]:
                    mutable_data["image"] = mutable_data[alias]
                    break

        # 3. Handle string image URLs or empty strings gracefully
        # If the frontend passes an existing URL string (e.g. "http://localhost:8000/media/localities/images/patia.jpg" or "/media/..."),
        # or an empty string/null, remove it from payload so DRF ImageField does not reject it as "The submitted data was not a file".
        if "image" in mutable_data:
            img_val = mutable_data["image"]
            if isinstance(img_val, str):
                mutable_data.pop("image")

        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        if not self.instance and "city" not in attrs:
            raise serializers.ValidationError({"city": "This field is required."})

        city = attrs.get("city") or (self.instance.city if self.instance else None)
        name = attrs.get("name") or (self.instance.name if self.instance else None)
        if city and name:
            qs = Locality.objects.filter(city=city, name__iexact=name.strip())
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({"name": f"A locality named '{name.strip()}' already exists in this city."})

        pincode = attrs.get("pincode")
        if pincode:
            pincode_clean = str(pincode).strip()
            attrs["pincode"] = pincode_clean
            if not pincode_clean.isalnum() or len(pincode_clean) > 10:
                raise serializers.ValidationError({"pincode": "Pincode must be an alphanumeric string of up to 10 characters."})

        lat = attrs.get("latitude")
        if lat is not None:
            if not (-90.0 <= float(lat) <= 90.0):
                raise serializers.ValidationError({"latitude": "Latitude must be between -90 and 90 degrees."})
            attrs["latitude"] = round(float(lat), 6)

        lon = attrs.get("longitude")
        if lon is not None:
            if not (-180.0 <= float(lon) <= 180.0):
                raise serializers.ValidationError({"longitude": "Longitude must be between -180 and 180 degrees."})
            attrs["longitude"] = round(float(lon), 6)

        return attrs

    def validate_image(self, value):
        if value and isinstance(value, UploadedFile):
            if value.size > 10 * 1024 * 1024:
                raise serializers.ValidationError("Image file size cannot exceed 10MB.")
        return value


# ─────────────────────────── City ───────────────────────────

class CityListSerializer(serializers.ModelSerializer):
    localities_count = serializers.IntegerField(source="localities.count", read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = City
        fields = [
            "id",
            "name",
            "state",
            "slug",
            "latitude",
            "longitude",
            "image",
            "image_url",
            "is_active",
            "localities_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]

    def get_image_url(self, obj):
        """Return the absolute URL for the primary cover image."""
        if obj.image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None


class CityDetailSerializer(serializers.ModelSerializer):
    localities = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    gallery = serializers.SerializerMethodField()

    class Meta:
        model = City
        fields = [
            "id",
            "name",
            "state",
            "slug",
            "latitude",
            "longitude",
            "image",
            "image_url",
            "gallery",
            "is_active",
            "localities",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "created_at", "updated_at"]

    def get_image_url(self, obj):
        """Return the absolute URL for the primary cover image."""
        if obj.image:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None

    def get_gallery(self, obj):
        """Return all additional gallery images."""
        images = obj.gallery_images.all()
        return CityImageSerializer(images, many=True, context=self.context).data

    def get_localities(self, obj):
        active_localities = obj.localities.filter(is_active=True)
        return LocalitySerializer(active_localities, many=True, context=self.context).data


class CityCreateUpdateSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = City
        fields = ["name", "state", "latitude", "longitude", "image", "is_active"]

    def to_internal_value(self, data):
        if hasattr(data, "dict"):
            mutable_data = {k: data.get(k) for k in data}
        elif isinstance(data, dict):
            mutable_data = data.copy()
        else:
            return super().to_internal_value(data)

        # Image aliases
        if "image" not in mutable_data or not mutable_data["image"]:
            for alias in ["city_image", "cityImage", "cover_image", "coverImage", "file", "photo"]:
                if alias in mutable_data and mutable_data[alias]:
                    mutable_data["image"] = mutable_data[alias]
                    break

        # String image URL handling
        if "image" in mutable_data:
            img_val = mutable_data["image"]
            if isinstance(img_val, str):
                mutable_data.pop("image")

        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        name = attrs.get("name") or (self.instance.name if self.instance else None)
        if name:
            name_clean = name.strip()
            attrs["name"] = name_clean
            qs = City.objects.filter(name__iexact=name_clean)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({"name": f"A city named '{name_clean}' already exists."})

        lat = attrs.get("latitude")
        if lat is not None:
            if not (-90.0 <= float(lat) <= 90.0):
                raise serializers.ValidationError({"latitude": "Latitude must be between -90 and 90 degrees."})
            attrs["latitude"] = round(float(lat), 6)

        lon = attrs.get("longitude")
        if lon is not None:
            if not (-180.0 <= float(lon) <= 180.0):
                raise serializers.ValidationError({"longitude": "Longitude must be between -180 and 180 degrees."})
            attrs["longitude"] = round(float(lon), 6)

        return attrs

    def validate_image(self, value):
        if value and isinstance(value, UploadedFile):
            if value.size > 10 * 1024 * 1024:
                raise serializers.ValidationError("Image file size cannot exceed 10MB.")
        return value
