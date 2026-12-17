from django.db import models
from django.utils.text import slugify


class City(models.Model):
    name = models.CharField(max_length=100, unique=True)
    state = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    image = models.ImageField(upload_to="cities/images/", null=True, blank=True, help_text="Primary cover image")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Cities"

    def save(self, *args, **kwargs):
        if not self.slug or (self.pk and City.objects.filter(pk=self.pk).exclude(name=self.name).exists()):
            base_slug = slugify(self.name) or "city"
            slug = base_slug
            counter = 1
            qs = City.objects.filter(slug=slug)
            if self.pk:
                qs = qs.exclude(pk=self.pk)
            while qs.exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
                qs = City.objects.filter(slug=slug)
                if self.pk:
                    qs = qs.exclude(pk=self.pk)
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name}, {self.state}"


class CityImage(models.Model):
    """Additional images for a City (gallery/multiple images)."""
    city = models.ForeignKey(
        City,
        on_delete=models.CASCADE,
        related_name="gallery_images",
    )
    image = models.ImageField(upload_to="cities/gallery/")
    caption = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0, help_text="Display order (lower = first)")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "uploaded_at"]
        verbose_name = "City Image"
        verbose_name_plural = "City Images"

    def __str__(self):
        return f"{self.city.name} — Image #{self.pk}"


class Locality(models.Model):
    city = models.ForeignKey(
        City,
        on_delete=models.CASCADE,
        related_name="localities",
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=180, blank=True)
    pincode = models.CharField(max_length=10, blank=True, null=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    image = models.ImageField(upload_to="localities/images/", null=True, blank=True, help_text="Primary cover image")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Localities"
        unique_together = (("city", "name"))

    def save(self, *args, **kwargs):
        city_name = self.city.name if self.city else ""
        if not self.slug or (self.pk and Locality.objects.filter(pk=self.pk).exclude(name=self.name, city=self.city).exists()):
            base_slug = slugify(f"{city_name}-{self.name}") or "locality"
            slug = base_slug
            counter = 1
            qs = Locality.objects.filter(slug=slug)
            if self.pk:
                qs = qs.exclude(pk=self.pk)
            while qs.exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
                qs = Locality.objects.filter(slug=slug)
                if self.pk:
                    qs = qs.exclude(pk=self.pk)
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.city.name})"


class LocalityImage(models.Model):
    """Additional images for a Locality (gallery/multiple images)."""
    locality = models.ForeignKey(
        Locality,
        on_delete=models.CASCADE,
        related_name="gallery_images",
    )
    image = models.ImageField(upload_to="localities/gallery/")
    caption = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0, help_text="Display order (lower = first)")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "uploaded_at"]
        verbose_name = "Locality Image"
        verbose_name_plural = "Locality Images"

    def __str__(self):
        return f"{self.locality.name} — Image #{self.pk}"
