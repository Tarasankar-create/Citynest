from rest_framework import serializers
from rest_framework.validators import UniqueValidator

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


class DualNameModelSerializer(serializers.ModelSerializer):
    extra_field_names = ["name", "value", "icon_input"]

    def create(self, validated_data):
        for f in self.extra_field_names:
            validated_data.pop(f, None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        for f in self.extra_field_names:
            validated_data.pop(f, None)
        return super().update(instance, validated_data)


class PropertyTypeConfigSerializer(DualNameModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    property_type_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=PropertyTypeConfig.objects.all(), message="A property type with this name already exists.")]
    )

    class Meta:
        model = PropertyTypeConfig
        fields = ["id", "name", "property_type_name", "icon", "description", "status", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("property_type_name"):
            ret["property_type_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("property_type_name"):
            raise serializers.ValidationError({"property_type_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.property_type_name
        data["icon"] = instance.icon or "fa-building"
        return data


class UnitTypeConfigSerializer(DualNameModelSerializer):
    value = serializers.CharField(required=False, write_only=True)
    name = serializers.CharField(required=False, write_only=True)
    unit_value = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=UnitTypeConfig.objects.all(), message="A unit type with this value already exists.")]
    )

    class Meta:
        model = UnitTypeConfig
        fields = ["id", "value", "name", "unit_value", "description", "status", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "value" in ret and not ret.get("unit_value"):
            ret["unit_value"] = ret["value"]
        elif "name" in ret and not ret.get("unit_value"):
            ret["unit_value"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("unit_value"):
            raise serializers.ValidationError({"unit_value": ["This field is required."], "value": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["value"] = instance.unit_value
        data["name"] = instance.unit_value
        return data


class FurnishingConfigSerializer(DualNameModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    furnishing_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=FurnishingConfig.objects.all(), message="A furnishing type with this name already exists.")]
    )

    class Meta:
        model = FurnishingConfig
        fields = ["id", "name", "furnishing_name", "description", "status", "created", "updated"]
        read_only_fields = ["created", "updated"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("furnishing_name"):
            ret["furnishing_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("furnishing_name"):
            raise serializers.ValidationError({"furnishing_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.furnishing_name
        return data


class FacingConfigSerializer(DualNameModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    facing_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=FacingConfig.objects.all(), message="A facing direction with this name already exists.")]
    )

    class Meta:
        model = FacingConfig
        fields = ["id", "name", "facing_name", "description", "status", "created", "updated"]
        read_only_fields = ["created", "updated"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("facing_name"):
            ret["facing_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("facing_name"):
            raise serializers.ValidationError({"facing_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.facing_name
        return data


class AmenitiesConfigSerializer(DualNameModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    amenity_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=AmenitiesConfig.objects.all(), message="An amenity with this name already exists.")]
    )
    icon_input = serializers.CharField(required=False, write_only=True)

    class Meta:
        model = AmenitiesConfig
        fields = ["id", "name", "amenity_name", "icon", "icon_class", "icon_input", "description", "status", "created", "updated"]
        read_only_fields = ["created", "updated"]
        extra_kwargs = {
            "icon": {"required": False, "allow_null": True},
            "icon_class": {"required": False, "allow_blank": True},
        }

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("amenity_name"):
            ret["amenity_name"] = ret["name"]

        icon_val = ret.get("icon")
        if isinstance(icon_val, str):
            ret["icon_class"] = icon_val
            ret.pop("icon", None)

        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("amenity_name"):
            raise serializers.ValidationError({"amenity_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.amenity_name
        if instance.icon:
            try:
                data["icon"] = instance.icon.url
            except Exception:
                data["icon"] = instance.icon_class or "fa-star"
        else:
            data["icon"] = instance.icon_class or "fa-star"
        data["icon_class"] = instance.icon_class or "fa-star"
        return data


class ListingTypeConfigSerializer(DualNameModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    type_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=ListingTypeConfig.objects.all(), message="A listing type with this name already exists.")]
    )

    class Meta:
        model = ListingTypeConfig
        fields = ["id", "name", "type_name", "description", "status", "created", "updated"]
        read_only_fields = ["created", "updated"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("type_name"):
            ret["type_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("type_name"):
            raise serializers.ValidationError({"type_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.type_name
        return data


class RentAgreementServiceConfigSerializer(DualNameModelSerializer):
    """Serializer for Admin-managed Rent Agreement services."""
    name = serializers.CharField(required=False, write_only=True)
    service_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=RentAgreementServiceConfig.objects.all(), message="A rent agreement service with this name already exists.")]
    )

    class Meta:
        model = RentAgreementServiceConfig
        fields = ["id", "name", "service_name", "description", "status", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("service_name"):
            ret["service_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not self.instance and not attrs.get("service_name"):
            raise serializers.ValidationError({"service_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.service_name
        return data


class PossessionTypeConfigSerializer(DualNameModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    type_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=PossessionTypeConfig.objects.all(), message="A possession type with this name already exists.")]
    )

    class Meta:
        model = PossessionTypeConfig
        fields = ["id", "name", "type_name", "description", "status", "created", "updated"]
        read_only_fields = ["created", "updated"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("type_name"):
            ret["type_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("type_name"):
            raise serializers.ValidationError({"type_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.type_name
        return data


class RentAgreementServiceConfigSerializer(DualNameModelSerializer):
    """Serializer for Admin-managed Rent Agreement services."""
    name = serializers.CharField(required=False, write_only=True)
    service_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=RentAgreementServiceConfig.objects.all(), message="A rent agreement service with this name already exists.")]
    )

    class Meta:
        model = RentAgreementServiceConfig
        fields = ["id", "name", "service_name", "description", "status", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("service_name"):
            ret["service_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not self.instance and not attrs.get("service_name"):
            raise serializers.ValidationError({"service_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.service_name
        return data


class ParkingTypeConfigSerializer(DualNameModelSerializer):
    name = serializers.CharField(required=False, write_only=True)
    type_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=ParkingTypeConfig.objects.all(), message="A parking type with this name already exists.")]
    )

    class Meta:
        model = ParkingTypeConfig
        fields = ["id", "name", "type_name", "description", "status", "created", "updated"]
        read_only_fields = ["created", "updated"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("type_name"):
            ret["type_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not attrs.get("type_name"):
            raise serializers.ValidationError({"type_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.type_name
        return data


class RentAgreementServiceConfigSerializer(DualNameModelSerializer):
    """Serializer for Admin-managed Rent Agreement services."""
    name = serializers.CharField(required=False, write_only=True)
    service_name = serializers.CharField(
        required=False,
        validators=[UniqueValidator(queryset=RentAgreementServiceConfig.objects.all(), message="A rent agreement service with this name already exists.")]
    )

    class Meta:
        model = RentAgreementServiceConfig
        fields = ["id", "name", "service_name", "description", "status", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def to_internal_value(self, data):
        ret = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in ret and not ret.get("service_name"):
            ret["service_name"] = ret["name"]
        return super().to_internal_value(ret)

    def validate(self, attrs):
        if not self.instance and not attrs.get("service_name"):
            raise serializers.ValidationError({"service_name": ["This field is required."], "name": ["This field is required."]})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["name"] = instance.service_name
        return data


class HeroScrollImageConfigSerializer(serializers.ModelSerializer):
    """Serializer for Admin-managed Hero Section horizontal scroll images."""
    ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
    MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024

    image_url = serializers.SerializerMethodField()

    class Meta:
        model = HeroScrollImageConfig
        fields = ["id", "image", "image_url", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "image_url", "created_at", "updated_at"]
        extra_kwargs = {
            "image": {"required": False},
        }

    def to_internal_value(self, data):
        ret = data.dict() if hasattr(data, "dict") else (data.copy() if hasattr(data, "copy") else dict(data))
        if "image" not in ret:
            for alias in ("file", "hero_image", "heroImage"):
                if alias in ret and ret.get(alias) not in (None, ""):
                    ret["image"] = ret[alias]
                    break
        if "status" not in ret:
            if "is_active" in ret:
                ret["status"] = ret["is_active"]
            elif "isActive" in ret:
                ret["status"] = ret["isActive"]
        return super().to_internal_value(ret)

    def validate_image(self, value):
        import os
        ext = os.path.splitext(getattr(value, "name", "") or "")[1].lower()
        if ext not in self.ALLOWED_EXTENSIONS:
            raise serializers.ValidationError(
                f"Unsupported image format '{ext}'. Allowed: {', '.join(sorted(self.ALLOWED_EXTENSIONS))}."
            )
        if getattr(value, "size", 0) > self.MAX_IMAGE_SIZE_BYTES:
            raise serializers.ValidationError("Image size must not exceed 10 MB.")
        return value

    def validate(self, attrs):
        if self.instance is None and not attrs.get("image"):
            raise serializers.ValidationError({"image": ["This field is required."]})
        return attrs

    def update(self, instance, validated_data):
        new_image = validated_data.get("image")
        old_storage = instance.image.storage if new_image and instance.image else None
        old_name = instance.image.name if new_image and instance.image else None
        updated = super().update(instance, validated_data)
        if old_storage and old_name and old_name != (updated.image.name if updated.image else None):
            old_storage.delete(old_name)
        return updated

    def get_image_url(self, obj):
        if not obj.image:
            return None
        request = self.context.get("request")
        url = obj.image.url
        return request.build_absolute_uri(url) if request else url
