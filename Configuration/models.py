from django.db import models


class PropertyTypeConfig(models.Model):
    property_type_name = models.CharField(max_length=100, unique=True)
    icon = models.CharField(max_length=100, blank=True, null=True, default="fa-building")
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.property_type_name


class UnitTypeConfig(models.Model):
    unit_value = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.unit_value


class FurnishingConfig(models.Model):
    furnishing_name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.furnishing_name


class FacingConfig(models.Model):
    facing_name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.facing_name


class AmenitiesConfig(models.Model):
    amenity_name = models.CharField(max_length=100, unique=True)
    icon = models.ImageField(upload_to="amenities/icons/", blank=True, null=True)
    icon_class = models.CharField(max_length=100, blank=True, null=True, default="fa-star")
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.amenity_name


class ListingTypeConfig(models.Model):
    type_name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.type_name


class PossessionTypeConfig(models.Model):
    type_name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.type_name


class ParkingTypeConfig(models.Model):
    type_name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, null=True)
    status = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.type_name


class RentAgreementServiceConfig(models.Model):
    """Admin-configured Rent Agreement services shown to buyers."""
    service_name = models.CharField(max_length=150, unique=True)
    description = models.TextField(blank=True, null=True)
    status = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.service_name


class HeroScrollImageConfig(models.Model):
    """Admin-configured images for the public hero section horizontal scroll."""
    image = models.ImageField(upload_to="hero/scroll_images/")
    status = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "Hero Scroll Image"
        verbose_name_plural = "Hero Scroll Images"

    def __str__(self):
        status_label = "Active" if self.status else "Inactive"
        return f"HeroScrollImage #{self.id} ({status_label})"
