import logging
import time
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection, close_old_connections, transaction
from django.utils import timezone

from LoginAccess.models import Admin, UserRoles
from Listings.models import (
    PropertyListing,
    PropertyMedia,
    ModerationStatus,
    ListingVerificationStatus,
    PropertyAvailabilityStatus,
    PropertyRequest,
    PropertyRequestStatus,
    PropertyRequestPaymentStatus,
)
from ContentManagement.models import (
    BannerCampaign,
    BannerPlacement,
    BannerPlan,
    BannerQueueStatus,
    NewsArticle,
    HotTopic,
    NewsCategory,
)
from ServiceProvider.models import (
    ServiceProviderProfile,
    ServiceProviderKYC,
    ProviderServiceListing,
    ServiceCategory,
    ServiceListingStatus,
    VenueTier,
    VenueHallDetail,
    VenueHallSpace,
)
from Builder.models import BuilderProject
from HomeLoans.models import BankListing, BankPartner
from Insurance.models import InsuranceProvider

logger = logging.getLogger(__name__)

PROPERTY_SAMPLE_IMAGE = "properties/images/living_room.jpg"
BANNER_SAMPLE_IMAGE = "content/banners/cover.jpg"
SERVICE_SAMPLE_IMAGE = "services/listings/test_large_cover.jpg"
SERVICE_GALLERY_SAMPLE = "services/gallery/pest_service.png"


def run_with_retry(func, max_attempts=5, delay=1.0):
    """Executes a database function with retries for SQLite locked errors."""
    for attempt in range(1, max_attempts + 1):
        try:
            return func()
        except Exception as exc:
            if "database is locked" in str(exc).lower() and attempt < max_attempts:
                close_old_connections()
                time.sleep(delay * attempt)
            else:
                raise


def get_or_create_test_user(email, full_name, mobile_number, role, fallback_prefix="TEST"):
    """
    Safely retrieves an existing user of that role, or creates one directly
    without triggering select_for_update on monthly counter table.
    """
    user = Admin.objects.filter(email=email).first()
    if not user:
        user = Admin.objects.filter(mobile_number=mobile_number).first()

    if not user:
        today = timezone.now().date()
        prefix_map = {
            UserRoles.OWNER: "OW",
            UserRoles.BUILDER: "BL",
            UserRoles.SERVICE_PROVIDER: "SP",
            UserRoles.ADMIN: "A",
        }
        prefix = prefix_map.get(role, fallback_prefix)
        counter = 1
        user_id = f"{prefix}{today:%d%m%y}99{counter:02d}"
        while Admin.objects.filter(user_id=user_id).exists():
            counter += 1
            user_id = f"{prefix}{today:%d%m%y}99{counter:02d}"

        clean_mobile = mobile_number
        while Admin.objects.filter(mobile_number=clean_mobile).exists():
            counter += 1
            clean_mobile = f"91986109{counter:04d}"

        def _create():
            u = Admin(
                user_id=user_id,
                name=full_name,
                email=email,
                mobile_number=clean_mobile,
                role=role,
                is_active=True,
                is_verified=True,
            )
            u.set_password("TestPassword@123")
            u.save()
            return u

        user = run_with_retry(_create)

    return user


def get_or_create_sp_user(email, full_name, mobile_number, unique_idx):
    """
    Safely retrieves or creates a distinct SERVICE_PROVIDER user for each service.
    Guarantees 1-to-1 uniqueness for ServiceProviderProfile.
    """
    user = Admin.objects.filter(email=email).first()
    if not user:
        user = Admin.objects.filter(mobile_number=mobile_number).first()

    if not user:
        today = timezone.now().date()
        counter = unique_idx
        user_id = f"SP{today:%d%m%y}77{counter:02d}"
        while Admin.objects.filter(user_id=user_id).exists():
            counter += 1
            user_id = f"SP{today:%d%m%y}77{counter:02d}"

        clean_mobile = mobile_number
        while Admin.objects.filter(mobile_number=clean_mobile).exists():
            counter += 1
            clean_mobile = f"91986107{counter:04d}"

        def _create():
            u = Admin(
                user_id=user_id,
                name=full_name,
                email=email,
                mobile_number=clean_mobile,
                role=UserRoles.SERVICE_PROVIDER,
                is_active=True,
                is_verified=True,
            )
            u.set_password("TestPassword@123")
            u.save()
            return u

        user = run_with_retry(_create)

    return user


class Command(BaseCommand):
    help = "Seeds 10 Test Property Listings, 10 Test Services, and 10 Test Advertise With Us Campaigns."

    def handle(self, *args, **options):
        # Prevent any network SMTP calls during seeding
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

        # Configure SQLite connection timeout for high concurrency
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("PRAGMA busy_timeout = 60000;")
        except Exception:
            pass

        self.stdout.write(self.style.MIGRATE_HEADING("=== SEEDING TEST DATA FOR CITYNEST ==="))

        # 1. Base users (Owner, Builder, Service Provider)
        owner_user = get_or_create_test_user(
            email="testowner.citynest@gmail.com",
            full_name="Rajesh Mohapatra",
            mobile_number="919861000001",
            role=UserRoles.OWNER,
            fallback_prefix="OW",
        )
        builder_user = get_or_create_test_user(
            email="testbuilder.citynest@gmail.com",
            full_name="Grand Horizon Developers",
            mobile_number="919861000002",
            role=UserRoles.BUILDER,
            fallback_prefix="BL",
        )
        sp_user = get_or_create_test_user(
            email="testsp.citynest@gmail.com",
            full_name="Opulent Living Studios",
            mobile_number="919861000003",
            role=UserRoles.SERVICE_PROVIDER,
            fallback_prefix="SP",
        )

        self.stdout.write(f"Users ready: Owner={owner_user.user_id}, Builder={builder_user.user_id}, SP={sp_user.user_id}")

        # 2. Seed 10 Listings
        listings = self._seed_listings(owner_user)

        # 3. Seed 10 Services
        services = self._seed_services(sp_user)

        # 4. Seed 10 Advertise With Us
        ads = self._seed_ads(
            builder_user=builder_user,
            owner_user=owner_user,
            sp_user=sp_user,
            sample_listing=listings[0] if listings else None,
            sample_service=services[0] if services else None,
        )

        # 5. Seed 10 Bank Listings
        bank_listings = self._seed_bank_listings()

        # 6. Seed 10 Insurance Providers
        insurance_providers = self._seed_insurance_listings()

        # 7. Seed 10 Content Management Articles
        articles = self._seed_articles()

        close_old_connections()
        self.stdout.write(self.style.SUCCESS(
            f"\nSUCCESS! Seeded {len(listings)} Listings, {len(services)} Services, {len(ads)} Advertise Campaigns, "
            f"{len(bank_listings)} Bank Listings, {len(insurance_providers)} Insurance Providers, and {len(articles)} News Articles."
        ))

    def _seed_listings(self, owner_user):
        self.stdout.write("\n-- Seeding 10 Property Listings --")
        today = timezone.now().date()

        listings_data = [
            {
                "listing_type": "Sale",
                "sale_type": "Resale",
                "property_type": "Flat",
                "listing_title": "Grand Vista 3BHK Luxury High-Rise Apartment in Patia",
                "city": "Bhubaneswar",
                "locality": "Patia",
                "landmark": "Near KIIT Square",
                "pincode": "751024",
                "full_address": "Tower B, Flat 802, Grand Vista Heights, Patia, Bhubaneswar, Odisha 751024",
                "noof_bhk": "3 BHK",
                "carpet_area": "1450 sqft",
                "builtup_area": "1820 sqft",
                "floor_number": "8",
                "total_floors": "16",
                "property_age": "1-3 years",
                "facing_direction": "East",
                "furnishing": "Semi-Furnished",
                "parking_type": "Covered",
                "possession_status": "Ready to Move",
                "property_price": Decimal("11500000.00"),
                "price_unit": "Total Price",
                "if_negotiable": True,
                "maintenance_charges": "3200/mo",
                "bathrooms": "3",
                "amenities": ["Lift", "Swimming Pool", "Gymnasium", "Club House", "24x7 Security", "Power Backup", "Covered Parking", "Intercom", "Park / Garden"],
                "description": "Spacious, sunlit 3BHK east-facing luxury flat overlooking green park. High ceiling, Italian marble finish in living hall, modular kitchen with chimney, 2 dedicated covered car parking spaces, 24/7 security & CCTV.",
                "is_featured": True,
                "is_popular": True,
                "views_count": 340,
            },
            {
                "listing_type": "Sale",
                "sale_type": "New",
                "property_type": "Villa",
                "listing_title": "Imperial Crown 4BHK Duplex Villa with Private Garden in Khandagiri",
                "city": "Bhubaneswar",
                "locality": "Khandagiri",
                "landmark": "Near Khandagiri Caves Heritage Park",
                "pincode": "751030",
                "full_address": "Plot 42, Imperial Crown Enclave, Khandagiri, Bhubaneswar, Odisha 751030",
                "noof_bhk": "4 BHK",
                "carpet_area": "2600 sqft",
                "builtup_area": "3150 sqft",
                "floor_number": "G+1",
                "total_floors": "2",
                "property_age": "Under Construction",
                "facing_direction": "North-East",
                "furnishing": "Unfurnished",
                "parking_type": "Covered",
                "possession_status": "Under Construction",
                "property_price": Decimal("22500000.00"),
                "price_unit": "Total Price",
                "if_negotiable": False,
                "maintenance_charges": "4500/mo",
                "bathrooms": "4",
                "amenities": ["Private Garden", "Covered Parking", "Solar Power", "24x7 Security", "Gated Society", "Rainwater Harvesting", "Vastu Compliant"],
                "description": "Ultra-luxurious 4BHK duplex villa with expansive private landscaped garden, double-height ceiling in drawing room, personal EV charging port, and clubhouse access in an exclusive gated villa community.",
                "is_featured": True,
                "is_popular": False,
                "views_count": 285,
            },
            {
                "listing_type": "Rent",
                "sale_type": "Resale",
                "property_type": "Studio Apartment",
                "listing_title": "Fully Furnished Modern 1BHK Studio Apartment near Infocity Patia",
                "city": "Bhubaneswar",
                "locality": "Patia",
                "landmark": "Adjacent to Infocity SEZ Gate 2",
                "pincode": "751024",
                "full_address": "Flat 304, Silicon Heights, Infocity Avenue, Patia, Bhubaneswar, Odisha 751024",
                "noof_bhk": "1 BHK",
                "carpet_area": "520 sqft",
                "builtup_area": "640 sqft",
                "floor_number": "3",
                "total_floors": "6",
                "property_age": "0-1 years",
                "facing_direction": "North",
                "furnishing": "Furnished",
                "parking_type": "Open",
                "possession_status": "Ready to Move",
                "property_price": Decimal("19500.00"),
                "price_unit": "per month",
                "security_deposit": "39000.00",
                "maintenance_charges": "1200/mo",
                "if_negotiable": True,
                "bathrooms": "1",
                "amenities": ["WiFi Internet", "Air Conditioning", "Refrigerator", "Washing Machine", "Lift", "Power Backup", "Security Guard", "RO Water Purifier"],
                "description": "Chic, fully furnished compact studio apartment ideally designed for IT corporate executives or research scholars. Includes queen bed, high-speed WiFi, smart Android TV, inverter AC, fully equipped modular kitchenette.",
                "is_featured": False,
                "is_popular": True,
                "views_count": 412,
            },
            {
                "listing_type": "Rent",
                "sale_type": "Commercial",
                "property_type": "Commercial Office",
                "listing_title": "Grade-A Furnished IT Corporate Office Space in Saheed Nagar",
                "city": "Bhubaneswar",
                "locality": "Saheed Nagar",
                "landmark": "Near BMC Bhawani Mall",
                "pincode": "751007",
                "full_address": "Level 5, Metro Business Tower, Janpath Road, Saheed Nagar, Bhubaneswar, Odisha 751007",
                "noof_bhk": "",
                "carpet_area": "2800 sqft",
                "builtup_area": "3400 sqft",
                "floor_number": "5",
                "total_floors": "10",
                "property_age": "2-5 years",
                "facing_direction": "East",
                "furnishing": "Furnished",
                "parking_type": "Covered",
                "possession_status": "Ready to Move",
                "property_price": Decimal("185000.00"),
                "price_unit": "per month",
                "security_deposit": "1100000.00",
                "maintenance_charges": "15000/mo",
                "if_negotiable": False,
                "bathrooms": "4",
                "amenities": ["Central AC", "High Speed Lifts", "100% DG Power Backup", "Dedicated Server Room", "Conference Hall", "Cafeteria", "24x7 Security & CCTV", "Biometric Access"],
                "description": "Plug & play Grade-A commercial office space with 48 linear workstations, 3 executive director cabins, 12-seater boardroom with video conferencing projector, reception lobby, pantry, and server room.",
                "is_featured": False,
                "is_popular": False,
                "views_count": 190,
            },
            {
                "listing_type": "Sale",
                "sale_type": "Commercial",
                "property_type": "Commercial Shop",
                "listing_title": "Prime Main-Road Corner Commercial Showroom in Jaydev Vihar",
                "city": "Bhubaneswar",
                "locality": "Jaydev Vihar",
                "landmark": "Opposite Pal Heights Mall",
                "pincode": "751013",
                "full_address": "Shop G-01 & G-02, Pinnacle Plaza, Jaydev Vihar, Bhubaneswar, Odisha 751013",
                "noof_bhk": "",
                "carpet_area": "1550 sqft",
                "builtup_area": "1900 sqft",
                "floor_number": "Ground",
                "total_floors": "5",
                "property_age": "New",
                "facing_direction": "North",
                "furnishing": "Unfurnished",
                "parking_type": "Open",
                "possession_status": "Ready to Move",
                "property_price": Decimal("34000000.00"),
                "price_unit": "Total Price",
                "if_negotiable": True,
                "bathrooms": "2",
                "amenities": ["Main Road Facing", "High Footfall Zone", "Large Glass Facade", "Visitor Parking", "Fire Sprinkler System", "3 Phase Commercial Power"],
                "description": "Ultra-high visibility 60ft frontage commercial showroom on prime Jaydev Vihar junction. Exceptional daily footfall, dual entry, dedicated customer parking, ideal for flagship jewelry, electronics or fashion brand showroom.",
                "is_featured": True,
                "is_popular": True,
                "views_count": 520,
            },
            {
                "listing_type": "Sale",
                "sale_type": "Resale",
                "property_type": "Plot",
                "listing_title": "BDA Approved Freehold Residential Corner Plot in Kalarahanga",
                "city": "Bhubaneswar",
                "locality": "Kalarahanga",
                "landmark": "Near Sai International Residential School",
                "pincode": "751024",
                "full_address": "Plot No. 128, Green Valley Layout, Kalarahanga, Bhubaneswar, Odisha 751024",
                "noof_bhk": "",
                "carpet_area": "2400 sqft",
                "builtup_area": "2400 sqft",
                "floor_number": "",
                "total_floors": "",
                "property_age": "New",
                "facing_direction": "East",
                "furnishing": "Unfurnished",
                "parking_type": "Open",
                "possession_status": "Immediate",
                "property_price": Decimal("5800000.00"),
                "price_unit": "Total Price",
                "if_negotiable": True,
                "bathrooms": "",
                "amenities": ["BDA Approved Layout", "40 Ft Wide Blacktop Road", "Underground Drainage", "Electricity Line Available", "Clear Title", "Gated Boundary Wall"],
                "description": "Prime residential corner plot with clear mutation, spotless BDA sanction, and 40ft blacktop approach road. Fully compounded with iron gate, borewell and transformer connection ready. Immediate registry.",
                "is_featured": False,
                "is_popular": False,
                "views_count": 210,
            },
            {
                "listing_type": "Sale",
                "sale_type": "New",
                "property_type": "Penthouse",
                "listing_title": "Royal Sky-Penthouse with Private Infinity Jacuzzi in Chandrasekharpur",
                "city": "Bhubaneswar",
                "locality": "Chandrasekharpur",
                "landmark": "Near Care Hospitals",
                "pincode": "751016",
                "full_address": "Penthouse PH-1, 15th & 16th Floor, Skyview Serenity, Chandrasekharpur, Bhubaneswar, Odisha 751016",
                "noof_bhk": "4 BHK",
                "carpet_area": "3400 sqft",
                "builtup_area": "4200 sqft",
                "floor_number": "15",
                "total_floors": "15",
                "property_age": "0-1 years",
                "facing_direction": "North-East",
                "furnishing": "Furnished",
                "parking_type": "Covered",
                "possession_status": "Ready to Move",
                "property_price": Decimal("38500000.00"),
                "price_unit": "Total Price",
                "if_negotiable": False,
                "maintenance_charges": "6500/mo",
                "bathrooms": "5",
                "amenities": ["Private Rooftop Jacuzzi", "Panoramic City Skyline View", "Smart Home Automation", "Private High-Speed Elevator", "3 Covered Car Parks", "Helipad Access", "Infinity Club Pool"],
                "description": "Spectacular duplex penthouse offering unmatched 360-degree skyline views of Chandrasekharpur. Features private open-air temperature-controlled jacuzzi, home theatre room, imported German modular kitchen, and smart voice-controlled home automation.",
                "is_featured": True,
                "is_popular": True,
                "views_count": 680,
            },
            {
                "listing_type": "Rent",
                "sale_type": "Resale",
                "property_type": "House",
                "listing_title": "Spacious 3BHK Builder Floor with Wide Balconies in Nayapalli",
                "city": "Bhubaneswar",
                "locality": "Nayapalli",
                "landmark": "Near IRC Village Community Centre",
                "pincode": "751012",
                "full_address": "First Floor, N-3/218, IRC Village, Nayapalli, Bhubaneswar, Odisha 751012",
                "noof_bhk": "3 BHK",
                "carpet_area": "1550 sqft",
                "builtup_area": "1800 sqft",
                "floor_number": "1",
                "total_floors": "2",
                "property_age": "3-5 years",
                "facing_direction": "South-East",
                "furnishing": "Semi-Furnished",
                "parking_type": "Covered",
                "possession_status": "Ready to Move",
                "property_price": Decimal("32000.00"),
                "price_unit": "per month",
                "security_deposit": "64000.00",
                "maintenance_charges": "1500/mo",
                "if_negotiable": True,
                "bathrooms": "3",
                "amenities": ["Covered Car Parking", "24 Hours Water Supply", "Pooja Room", "Separate Utility Area", "Wide Balconies", "CCTV Security"],
                "description": "Well-ventilated independent first-floor builder residence in peaceful residential neighborhood of IRC Village, Nayapalli. Dedicated covered parking, 2 wide balconies, separate pooja room, and woodcraft wardrobes.",
                "is_featured": False,
                "is_popular": False,
                "views_count": 175,
            },
            {
                "listing_type": "Rent",
                "sale_type": "Commercial",
                "property_type": "Warehouse",
                "listing_title": "Pre-Engineered Heavy Industrial Warehouse with Loading Bays in Mancheswar",
                "city": "Bhubaneswar",
                "locality": "Mancheswar",
                "landmark": "Mancheswar Industrial Estate Sector A",
                "pincode": "751010",
                "full_address": "Plot B-14, Industrial Estate, Mancheswar, Bhubaneswar, Odisha 751010",
                "noof_bhk": "",
                "carpet_area": "7200 sqft",
                "builtup_area": "8000 sqft",
                "floor_number": "Ground",
                "total_floors": "1",
                "property_age": "1-3 years",
                "facing_direction": "East",
                "furnishing": "Unfurnished",
                "parking_type": "Open",
                "possession_status": "Ready to Move",
                "property_price": Decimal("110000.00"),
                "price_unit": "per month",
                "security_deposit": "660000.00",
                "if_negotiable": True,
                "bathrooms": "2",
                "amenities": ["28 Ft Clear Eave Height", "Heavy Vehicle Container Bay", "Laser Screed Industrial Flooring", "3-Phase 50kVA Power", "Fire Hydrant System", "Security Watchtower"],
                "description": "Modern pre-engineered building (PEB) structure warehouse located in Mancheswar Industrial Estate. Features 2 heavy trailer container loading docks, FM2 heavy-load flooring, 24/7 security booth, and high eave clearance.",
                "is_featured": False,
                "is_popular": False,
                "views_count": 140,
            },
            {
                "listing_type": "Sale",
                "sale_type": "Resale",
                "property_type": "Flat",
                "listing_title": "Ready-to-Move 2BHK Value Apartment in Hanspal",
                "city": "Bhubaneswar",
                "locality": "Hanspal",
                "landmark": "Near NH-16 Toll Plaza",
                "pincode": "751010",
                "full_address": "Block C, Flat 401, Riverbreeze Greens, Hanspal, Bhubaneswar, Odisha 751010",
                "noof_bhk": "2 BHK",
                "carpet_area": "950 sqft",
                "builtup_area": "1180 sqft",
                "floor_number": "4",
                "total_floors": "5",
                "property_age": "2-3 years",
                "facing_direction": "East",
                "furnishing": "Semi-Furnished",
                "parking_type": "Covered",
                "possession_status": "Ready to Move",
                "property_price": Decimal("4950000.00"),
                "price_unit": "Total Price",
                "if_negotiable": True,
                "maintenance_charges": "1800/mo",
                "bathrooms": "2",
                "amenities": ["Lift", "Covered Parking", "Children Play Area", "24x7 Water Supply", "Community Hall", "Intercom"],
                "description": "Exceptional value 2BHK home on NH-16 Hanspal corridor with direct highway connectivity to Cuttack and Bhubaneswar airport. Clean title, SBI pre-approved home loan, ready for immediate handover.",
                "is_featured": False,
                "is_popular": True,
                "views_count": 290,
            },
        ]

        created_listings = []
        for idx, item in enumerate(listings_data, start=1):
            is_feat = item.pop("is_featured", False)
            is_pop = item.pop("is_popular", False)
            views = item.pop("views_count", 0)

            # Pre-assign listing_id to skip select_for_update() on ListingIdMonthlyCounter
            explicit_id = f"LST{today:%d%m%y}{1000 + idx:04d}"

            def _seed_one_listing():
                listing = PropertyListing.objects.filter(listing_title=item["listing_title"]).first()
                if not listing:
                    listing = PropertyListing(
                        listing_id=explicit_id,
                        user=owner_user.user_id,
                        **item,
                        moderation_status=ModerationStatus.APPROVED,
                        is_active=True,
                        verification_status=ListingVerificationStatus.VERIFIED,
                        availability_status=PropertyAvailabilityStatus.AVAILABLE,
                        is_featured=is_feat,
                        featured_until=timezone.now() + timedelta(days=60) if is_feat else None,
                        featured_at=timezone.now() if is_feat else None,
                        is_popular=is_pop,
                        views_count=views,
                        approved_at=timezone.now(),
                        expires_at=timezone.now() + timedelta(days=90),
                    )
                    listing.save()
                    is_new = True
                else:
                    for k, v in item.items():
                        setattr(listing, k, v)
                    listing.moderation_status = ModerationStatus.APPROVED
                    listing.is_active = True
                    listing.verification_status = ListingVerificationStatus.VERIFIED
                    listing.availability_status = PropertyAvailabilityStatus.AVAILABLE
                    listing.is_featured = is_feat
                    listing.is_popular = is_pop
                    listing.save()
                    is_new = False

                if not listing.media_files.exists():
                    PropertyMedia.objects.create(listing=listing, image=PROPERTY_SAMPLE_IMAGE)

                return listing, is_new

            listing, is_new = run_with_retry(_seed_one_listing)
            created_listings.append(listing)
            self.stdout.write(f"  [{'Created' if is_new else 'Updated'}] {listing.listing_id}: {listing.listing_title[:45]}")

        return created_listings

    def _seed_services(self, default_sp_user):
        self.stdout.write("\n-- Seeding 10 Services --")
        today = timezone.now().date()

        services_data = [
            {
                "category": ServiceCategory.INTERIOR,
                "provider_type": ServiceCategory.INTERIOR,
                "business_name": "Opulent Living Interiors & Architecture",
                "owner_name": "Priyanka Mohanty",
                "phone": "+91 94371 10001",
                "email": "priyanka.interiors@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Chandrasekharpur",
                "address": "Plot C-12, District Centre, Chandrasekharpur, Bhubaneswar 751016",
                "pincode": "751016",
                "experience_years": 8,
                "team_size": 18,
                "projects_completed": 95,
                "rating": Decimal("4.92"),
                "reviews_count": 48,
                "price_starting": Decimal("1200.00"),
                "price_unit": "per sqft",
                "working_hours": "09:30 AM - 07:30 PM",
                "about": "Award-winning interior design studio specializing in luxury residential apartments, villas, and boutique workspaces. We bring photorealistic 3D visualization, German fittings, and 10-year warranty craftsmanship.",
                "services_offered": ["Complete Home Interiors", "Modular Kitchen", "Wardrobes & Storage", "False Ceiling & Lighting", "3D Architectural Visualization", "Turnkey Renovations"],
            },
            {
                "category": ServiceCategory.PAINT,
                "provider_type": ServiceCategory.PAINT,
                "business_name": "Apex Pro Wall Care & Texture Painting",
                "owner_name": "Bikash Rout",
                "phone": "+91 94371 20002",
                "email": "bikash.paint@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Patia",
                "address": "Shree Vihar Lane 4, Patia, Bhubaneswar 751024",
                "pincode": "751024",
                "experience_years": 6,
                "team_size": 12,
                "projects_completed": 140,
                "rating": Decimal("4.85"),
                "reviews_count": 34,
                "price_starting": Decimal("18.00"),
                "price_unit": "per sqft",
                "working_hours": "08:00 AM - 06:00 PM",
                "about": "Certified Asian Paints and Dulux professional contractors providing dust-free mechanized sanding, damp-proof waterproofing, metallic texture finishes, and exterior weather defence coatings.",
                "services_offered": ["Exterior Weatherproof Coating", "Interior Luxury Emulsion", "Texture & Stencil Wall Art", "Waterproofing & Crack Sealing", "Wood & Metal Polish", "Mechanized Dustless Painting"],
            },
            {
                "category": ServiceCategory.CIVIL,
                "provider_type": ServiceCategory.CIVIL,
                "business_name": "Kalinga Turnkey Civil Construction & Remodeling",
                "owner_name": "Er. Soumya Ranjan Tripathy",
                "phone": "+91 94371 30003",
                "email": "soumya.civil@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Saheed Nagar",
                "address": "A-85, Saheed Nagar, Near Maharishi College Road, Bhubaneswar 751007",
                "pincode": "751007",
                "experience_years": 14,
                "team_size": 45,
                "projects_completed": 180,
                "rating": Decimal("4.90"),
                "reviews_count": 62,
                "price_starting": Decimal("1650.00"),
                "price_unit": "per sqft",
                "working_hours": "08:30 AM - 06:30 PM",
                "about": "Licensed civil engineers delivering end-to-end residential building construction, structural strengthening, foundation casting, floor additions, and modern facade renovation.",
                "services_offered": ["End-to-End Home Construction", "Structural RCC Framework", "Brickwork & Plastering", "Elevation Modernization", "Foundation Engineering", "Waterproofing Treatment"],
            },
            {
                "category": ServiceCategory.PLUMBING,
                "provider_type": ServiceCategory.PLUMBING,
                "business_name": "AquaFlow Master Plumbing & Sanitary Solutions",
                "owner_name": "Manoj Kumar Barik",
                "phone": "+91 94371 40004",
                "email": "manoj.plumbing@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Nayapalli",
                "address": "Plot 104, VIP Colony, Nayapalli, Bhubaneswar 751012",
                "pincode": "751012",
                "experience_years": 9,
                "team_size": 10,
                "projects_completed": 310,
                "rating": Decimal("4.80"),
                "reviews_count": 41,
                "price_starting": Decimal("349.00"),
                "price_unit": "per visit",
                "working_hours": "08:00 AM - 08:00 PM",
                "about": "Rapid response plumbing specialists offering CPVC concealed piping, sanitaryware fittings (Kohler, Jaquar), acoustic leak detection, overhead tank automated pressure pumping, and drain clearing.",
                "services_offered": ["Concealed Pipeline Installation", "Bathroom & Kitchen Sanitary Fixtures", "Water Leakage & Seepage Detection", "Overhead Tank & Pressure Motor Fitting", "Drainage Unclogging", "Geyser Pipeline Setup"],
            },
            {
                "category": ServiceCategory.ELECTRICAL,
                "provider_type": ServiceCategory.ELECTRICAL,
                "business_name": "VoltCraft Electricals & Smart Home Automation",
                "owner_name": "Amitesh Pattnaik",
                "phone": "+91 94371 50005",
                "email": "amitesh.voltcraft@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Jaydev Vihar",
                "address": "Plot 78, HIG Enclave, Jaydev Vihar, Bhubaneswar 751013",
                "pincode": "751013",
                "experience_years": 7,
                "team_size": 14,
                "projects_completed": 220,
                "rating": Decimal("4.88"),
                "reviews_count": 55,
                "price_starting": Decimal("399.00"),
                "price_unit": "per visit",
                "working_hours": "08:30 AM - 08:30 PM",
                "about": "Certified A-Grade electrical contractor for smart home WiFi lighting, main switchboard distribution boxes, inverter & online UPS systems, rooftop solar connectivity, and architectural magnetic track lighting.",
                "services_offered": ["Smart Switch & Automation Wiring", "Inverter & UPS Power Backup Installation", "Distribution Board & MCB Fixing", "Chandelier & Architectural LED Profile", "Short Circuit Repair", "Solar Panel Wiring"],
            },
            {
                "category": ServiceCategory.ARCHITECT,
                "provider_type": ServiceCategory.ARCHITECT,
                "business_name": "Studio Sthapati Architects & Urban Planners",
                "owner_name": "Ar. Ananya Senapati (AIIA, COA)",
                "phone": "+91 94371 60006",
                "email": "ananya.sthapati@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Patia",
                "address": "Tower 4, DLF Cybercity Road, Patia, Bhubaneswar 751024",
                "pincode": "751024",
                "experience_years": 11,
                "team_size": 16,
                "projects_completed": 85,
                "rating": Decimal("4.95"),
                "reviews_count": 73,
                "price_starting": Decimal("35.00"),
                "price_unit": "per sqft",
                "working_hours": "10:00 AM - 07:00 PM",
                "about": "Registered Council of Architecture firm specializing in BDA/ORERA regulatory approvals, energy-efficient biophilic residential design, structural BIM modeling, and contemporary parametric facades.",
                "services_offered": ["BDA & RERA Building Plan Sanction", "Vastu Compliant Architectural Floor Plans", "3D Ultra-Realistic Exterior Elevations", "Structural Stability Calculations", "Landscape Architecture", "Site Supervision & Quality Audits"],
            },
            {
                "category": ServiceCategory.PEST_CONTROL,
                "provider_type": ServiceCategory.PEST_CONTROL,
                "business_name": "UltraShield Herbal Pest & Termite Control",
                "owner_name": "Deepak Behera",
                "phone": "+91 94371 70007",
                "email": "deepak.pest@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Khandagiri",
                "address": "Shop 12, Jagamara Square, Khandagiri, Bhubaneswar 751030",
                "pincode": "751030",
                "experience_years": 8,
                "team_size": 15,
                "projects_completed": 450,
                "rating": Decimal("4.82"),
                "reviews_count": 89,
                "price_starting": Decimal("899.00"),
                "price_unit": "per service",
                "working_hours": "08:00 AM - 07:00 PM",
                "about": "Odisha Govt. licensed pest eradication service using WHO-approved, odorless, eco-herbal formulations safe for pets and children. Specialist in 5-year guaranteed pre/post-construction termite drill-fill-seal barriers.",
                "services_offered": ["Pre & Post Construction Anti-Termite Soil Treatment", "Herbal Cockroach Gel Baiting", "Bedbug Heat & Chemical Eradication", "Mosquito Thermal Fogging", "Rodent Burrow Baiting", "Wood-Borer Treatment"],
            },
            {
                "category": ServiceCategory.PACKERS_MOVERS,
                "provider_type": ServiceCategory.PACKERS_MOVERS,
                "business_name": "ExpressWay Safe Packers & Fast Movers",
                "owner_name": "Subhashish Nayak",
                "phone": "+91 94371 80008",
                "email": "subhashish.movers@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Rasulgarh",
                "address": "NH-16 By-Pass, Near Cuttack Road Junction, Rasulgarh, Bhubaneswar 751010",
                "pincode": "751010",
                "experience_years": 10,
                "team_size": 28,
                "projects_completed": 620,
                "rating": Decimal("4.87"),
                "reviews_count": 110,
                "price_starting": Decimal("4500.00"),
                "price_unit": "per move",
                "working_hours": "24 Hours Available",
                "about": "ISO 9001 certified packers and movers offering 5-layer bubble packing, closed container waterproof trucks, hydraulic tailgate loading, car carriers, transit insurance, and dedicated move managers.",
                "services_offered": ["Household Goods Packing & Relocation", "Vehicle Car & Bike Carrier Shifting", "Corporate Office Moving", "Multi-Layer Bubble & Foam Packing", "Secure Transit Insurance Cover", "Short & Long Term Warehousing"],
            },
            {
                "category": ServiceCategory.BANQUET,
                "provider_type": ServiceCategory.BANQUET,
                "business_name": "The Royal Orchid Banquet & Grand Convention Hall",
                "owner_name": "Ramesh Chandra Mohanty",
                "phone": "+91 94371 90009",
                "email": "royalorchid.banquet@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Patia",
                "address": "Orchid Boulevard, KIIT-Kalarahanga Road, Patia, Bhubaneswar 751024",
                "pincode": "751024",
                "experience_years": 12,
                "team_size": 35,
                "projects_completed": 340,
                "rating": Decimal("4.94"),
                "reviews_count": 124,
                "price_starting": Decimal("75000.00"),
                "price_unit": "per day",
                "working_hours": "07:00 AM - 11:30 PM",
                "venue_tier": VenueTier.LUXURY,
                "guest_capacity_min": 100,
                "guest_capacity_max": 800,
                "about": "Premier centrally air-conditioned pillar-free banquet complex designed for fairytale weddings, corporate annual galas, and engagement ceremonies. Features acoustic sound insulation, lavish bridal suites, and gourmet culinary setups.",
                "services_offered": ["Centrally Air Conditioned Crystal Hall", "In-House Gourmet Catering (Veg & Non-Veg)", "Bridal & Groom Green Rooms", "Valet Parking for 150+ Cars", "Acoustic DJ Sound & Stage Lighting", "100% DG Power Backup"],
                "spaces": [
                    {"name": "The Grand Crystal Ballroom", "space_type": "indoor_hall", "area_sqft": 4500, "price": Decimal("55000.00"), "guest_capacity_min": 100, "guest_capacity_max": 500},
                    {"name": "Imperial Conference Suite", "space_type": "indoor_hall", "area_sqft": 2000, "price": Decimal("25000.00"), "guest_capacity_min": 50, "guest_capacity_max": 180},
                ],
            },
            {
                "category": ServiceCategory.MANDAP,
                "provider_type": ServiceCategory.MANDAP,
                "business_name": "Mayfair Celebration Mandap & Open Green Lawn",
                "owner_name": "Sujata Panigrahi",
                "phone": "+91 94371 01010",
                "email": "mayfair.celebrations@citynest-test.com",
                "city": "Bhubaneswar",
                "state": "Odisha",
                "locality": "Kalarahanga",
                "address": "Near Sikharchandi Green Zone, Kalarahanga, Bhubaneswar 751024",
                "pincode": "751024",
                "experience_years": 9,
                "team_size": 40,
                "projects_completed": 210,
                "rating": Decimal("4.91"),
                "reviews_count": 98,
                "price_starting": Decimal("110000.00"),
                "price_unit": "per day",
                "working_hours": "06:00 AM - Midnight",
                "venue_tier": VenueTier.PREMIUM,
                "guest_capacity_min": 250,
                "guest_capacity_max": 1500,
                "about": "Sprawling landscaped outdoor wedding destination with traditional carved wooden mandap pavilion, manicured lush green lawns under the stars, ambient fairy lighting, and massive dedicated parking.",
                "services_offered": ["Sprawling Natural Grass Lawn", "Traditional Floral Wedding Mandap", "Stage Setup with LED Video Wall", "Vast Dedicated Parking for 200 Cars", "Bridal Luxury Suite", "Live Cooking Stalls Area"],
                "spaces": [
                    {"name": "Mayfair Royal Open Lawn", "space_type": "open_lawn", "area_sqft": 14000, "price": Decimal("80000.00"), "guest_capacity_min": 300, "guest_capacity_max": 1200},
                    {"name": "Shree Krishna Mandap Pavilion", "space_type": "covered_mandap", "area_sqft": 4000, "price": Decimal("45000.00"), "guest_capacity_min": 100, "guest_capacity_max": 400},
                ],
            },
        ]

        created_services = []
        for idx, item in enumerate(services_data, start=1):
            spaces_data = item.pop("spaces", None)
            venue_tier = item.pop("venue_tier", None)
            guest_min = item.pop("guest_capacity_min", None)
            guest_max = item.pop("guest_capacity_max", None)
            p_type = item.pop("provider_type")

            # Guaranteed unique distinct SP user per service
            sp_user = get_or_create_sp_user(
                email=item["email"],
                full_name=item["owner_name"],
                mobile_number=item["phone"].replace(" ", "").replace("+91", "91"),
                unique_idx=idx,
            )

            def _seed_one_service():
                # Profile: check by user first (since it's a OneToOneField), or by business_name
                profile = ServiceProviderProfile.objects.filter(user=sp_user).first()
                if not profile:
                    profile = ServiceProviderProfile.objects.filter(business_name=item["business_name"]).first()
                    if profile and profile.user:
                        current_sp_user = profile.user
                    else:
                        current_sp_user = sp_user
                else:
                    current_sp_user = sp_user

                if not profile:
                    profile = ServiceProviderProfile(
                        user=current_sp_user,
                        category=item["category"],
                        business_name=item["business_name"],
                        owner_name=item["owner_name"],
                        phone=item["phone"],
                        email=item["email"],
                        city=item["city"],
                        state=item["state"],
                        address=item["address"],
                        pincode=item["pincode"],
                        experience_years=item["experience_years"],
                        team_size=item["team_size"],
                        projects_completed=item["projects_completed"],
                        rating=item["rating"],
                        reviews_count=item["reviews_count"],
                        price_starting=item["price_starting"],
                        price_unit=item["price_unit"],
                        about=item["about"],
                        services_offered=item["services_offered"],
                        working_hours=item["working_hours"],
                        logo=SERVICE_GALLERY_SAMPLE,
                        cover_image=SERVICE_SAMPLE_IMAGE,
                        is_verified=True,
                        verification_status="approved",
                        verified_at=timezone.now(),
                        is_active=True,
                    )
                    profile.save()
                    is_new = True
                else:
                    for k, v in item.items():
                        setattr(profile, k, v)
                    profile.is_verified = True
                    profile.verification_status = "approved"
                    profile.is_active = True
                    profile.save()
                    is_new = False

                # KYC
                if not hasattr(profile, "kyc_details") or not ServiceProviderKYC.objects.filter(provider=profile).exists():
                    ServiceProviderKYC.objects.create(
                        provider=profile,
                        pan_number="ABCDE1234F",
                        gst_number="21ABCDE1234F1Z5",
                        certificate_number=f"TRADE-{profile.id:04d}",
                        kyc_status="approved",
                        verified_at=timezone.now(),
                    )

                # Venue Detail
                if venue_tier or spaces_data:
                    if not VenueHallDetail.objects.filter(provider=profile).exists():
                        VenueHallDetail.objects.create(
                            provider=profile,
                            venue_type=str(item["category"]),
                            hall_type="Banquet / Mandap Complex",
                            hall_capacity=guest_max or 500,
                            guest_capacity_min=guest_min or 100,
                            guest_capacity_max=guest_max or 800,
                            hall_size_sqft=6500,
                            price_per_day=item["price_starting"],
                            parking_available=True,
                            ac_available=True,
                            catering_available=True,
                            decoration_available=True,
                            sound_system=True,
                            stage_available=True,
                            changing_rooms=True,
                            amenities=item["services_offered"],
                        )

                # Listing with pre-assigned listing_id
                listing_title = f"{profile.business_name} - {profile.get_category_display()}"
                explicit_listing_id = f"SRV-LST-{today:%Y%m}-{1000 + idx:04d}"

                svc_listing = ProviderServiceListing.objects.filter(provider=profile).first()
                if not svc_listing:
                    svc_listing = ProviderServiceListing(
                        listing_id=explicit_listing_id,
                        provider=profile,
                        user=profile.user,
                        title=listing_title,
                        provider_type=p_type,
                        business_name=profile.business_name,
                        contact_person=profile.owner_name,
                        phone=profile.phone,
                        email=profile.email,
                        city=profile.city,
                        state=profile.state,
                        address=profile.address,
                        pincode=profile.pincode,
                        services_offered=profile.services_offered,
                        description=profile.about,
                        price_starting=profile.price_starting,
                        price_unit=profile.price_unit,
                        working_hours=profile.working_hours,
                        business_image=SERVICE_SAMPLE_IMAGE,
                        venue_tier=venue_tier,
                        guest_capacity_min=guest_min,
                        guest_capacity_max=guest_max,
                        amenities=profile.services_offered,
                        status=ServiceListingStatus.ACTIVE,
                        is_active=True,
                        approved_at=timezone.now(),
                        expires_at=timezone.now() + timedelta(days=90),
                        listing_duration_days=90,
                    )
                    svc_listing.save()
                else:
                    svc_listing.title = listing_title
                    svc_listing.provider_type = p_type
                    svc_listing.status = ServiceListingStatus.ACTIVE
                    svc_listing.is_active = True
                    svc_listing.save()

                if spaces_data:
                    for sp_data in spaces_data:
                        if not VenueHallSpace.objects.filter(listing=svc_listing, name=sp_data["name"]).exists():
                            VenueHallSpace.objects.create(
                                listing=svc_listing,
                                name=sp_data["name"],
                                space_type=sp_data["space_type"],
                                area_sqft=sp_data["area_sqft"],
                                price=sp_data["price"],
                                guest_capacity_min=sp_data["guest_capacity_min"],
                                guest_capacity_max=sp_data["guest_capacity_max"],
                                is_active=True,
                            )

                return svc_listing, is_new

            svc_listing, is_new = run_with_retry(_seed_one_service)
            created_services.append(svc_listing)
            self.stdout.write(f"  [{'Created' if is_new else 'Updated'}] {svc_listing.listing_id}: {svc_listing.business_name} ({svc_listing.provider_type})")

        return created_services

    def _seed_ads(self, builder_user, owner_user, sp_user, sample_listing, sample_service):
        self.stdout.write("\n-- Seeding 10 Advertise With Us Campaigns --")
        today = timezone.localdate()
        bp = BuilderProject.objects.first()

        campaigns_data = [
            {
                "title": "Utkal Royal Greens - Ultra Luxury 3 & 4 BHK Towers in Patia",
                "advertiser_name": "Utkal Builders & Developers Pvt Ltd",
                "advertiser_email": "sales@utkalbuilders.com",
                "advertiser_phone": "+91 94370 11001",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.GOLD,
                "plan_price": Decimal("9999.00"),
                "queue_status": BannerQueueStatus.ACTIVE,
                "is_pinned": True,
                "display_priority": 10,
                "target_city": "Bhubaneswar",
                "target_locality": "Patia",
                "cta_text": "Explore Project",
                "target_url": "https://citynest.in/projects/utkal-royal-greens",
                "ad_text": "0% Pre-EMI till possession! Sky pool, grand 25,000 sqft clubhouse & 80% open landscaped greens.",
                "post_type": "New Project",
                "req_status": PropertyRequestStatus.APPROVED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": True,
                "user": builder_user,
                "builder_project": bp,
            },
            {
                "title": "Falcon Riverside Crest - Premium Waterfront Living in Khandagiri",
                "advertiser_name": "Falcon Real Estate Group",
                "advertiser_email": "connect@falconrealty.in",
                "advertiser_phone": "+91 94370 22002",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.PREMIUM,
                "plan_price": Decimal("6999.00"),
                "queue_status": BannerQueueStatus.ACTIVE,
                "is_pinned": False,
                "display_priority": 8,
                "target_city": "Bhubaneswar",
                "target_locality": "Khandagiri",
                "cta_text": "Schedule Site Visit",
                "target_url": "https://citynest.in/projects/falcon-crest",
                "ad_text": "Serene waterfront luxury apartments with sports complex & smart IoT home automation.",
                "post_type": "New Project",
                "req_status": PropertyRequestStatus.APPROVED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": True,
                "user": builder_user,
                "builder_project": bp,
            },
            {
                "title": "DN Regalia Corporate Tower - Prime Grade-A Office Suites",
                "advertiser_name": "DN Homes Commercial Wing",
                "advertiser_email": "leasing@dnhomes.com",
                "advertiser_phone": "+91 94370 33003",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.GOLD,
                "plan_price": Decimal("7999.00"),
                "queue_status": BannerQueueStatus.QUEUED,
                "is_pinned": False,
                "display_priority": 9,
                "target_city": "Bhubaneswar",
                "target_locality": "Saheed Nagar",
                "cta_text": "Download Brochure",
                "target_url": "https://citynest.in/commercial/dn-regalia-suites",
                "ad_text": "Centrally air-conditioned plug-and-play corporate office spaces on Janpath. Pre-leased high ROI investment.",
                "post_type": "Commercial Launch",
                "req_status": PropertyRequestStatus.WAITLISTED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": False,
                "user": builder_user,
                "property_listing": sample_listing,
            },
            {
                "title": "Exclusive Resale: 4BHK Imperial Villa at Jaydev Vihar",
                "advertiser_name": "Dr. Rajesh Mohapatra (Owner)",
                "advertiser_email": "rajesh.mohapatra@example.com",
                "advertiser_phone": "+91 98610 44004",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.BASIC,
                "plan_price": Decimal("2999.00"),
                "queue_status": BannerQueueStatus.QUEUED,
                "is_pinned": False,
                "display_priority": 5,
                "target_city": "Bhubaneswar",
                "target_locality": "Jaydev Vihar",
                "cta_text": "Contact Owner",
                "target_url": "https://citynest.in/listings/imperial-villa",
                "ad_text": "Ready to occupy luxury duplex with private terrace garden & Italian marble finish. Direct from owner.",
                "post_type": "Property Promotion",
                "req_status": PropertyRequestStatus.WAITLISTED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": False,
                "user": owner_user,
                "property_listing": sample_listing,
            },
            {
                "title": "Odisha Real Estate & Architecture Expo 2026 at Janata Maidan",
                "advertiser_name": "CREDAI Odisha Chapter",
                "advertiser_email": "expo2026@credaiodisha.org",
                "advertiser_phone": "+91 674 2500500",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.PREMIUM,
                "plan_price": Decimal("5999.00"),
                "queue_status": BannerQueueStatus.QUEUED,
                "is_pinned": False,
                "display_priority": 7,
                "target_city": "All Cities",
                "target_locality": "",
                "cta_text": "Get Free Entry Pass",
                "target_url": "https://citynest.in/events/odisha-expo-2026",
                "ad_text": "Meet top 50+ developers, get exclusive spot-booking discounts & zero processing fee home loans.",
                "post_type": "Standalone Brand / Agency",
                "req_status": PropertyRequestStatus.WAITLISTED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": False,
                "user": builder_user,
            },
            {
                "title": "Opulent Living Interiors - Complete 3BHK Modular Design @ ₹4.99L",
                "advertiser_name": "Opulent Living Interior Studios",
                "advertiser_email": "projects@opulentinteriors.in",
                "advertiser_phone": "+91 94370 66006",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.GOLD,
                "plan_price": Decimal("8499.00"),
                "queue_status": BannerQueueStatus.QUEUED,
                "is_pinned": False,
                "display_priority": 9,
                "target_city": "Bhubaneswar",
                "target_locality": "Chandrasekharpur",
                "cta_text": "Claim 15% Discount",
                "target_url": "https://citynest.in/services/opulent-interiors",
                "ad_text": "Turn your bare flat into a designer sanctuary. Free 3D design walkthrough + 10-year warranty on marine ply.",
                "post_type": "Service Promotion",
                "req_status": PropertyRequestStatus.WAITLISTED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": False,
                "user": sp_user,
                "service_listing": sample_service,
            },
            {
                "title": "Metro City Square - High Street Commercial Plaza & Multiplex",
                "advertiser_name": "Metro Builders Infra Ltd",
                "advertiser_email": "invest@metrobuilders.com",
                "advertiser_phone": "+91 94370 77007",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.GOLD,
                "plan_price": Decimal("9999.00"),
                "queue_status": BannerQueueStatus.ACTIVE,
                "is_pinned": False,
                "display_priority": 7,
                "target_city": "Bhubaneswar",
                "target_locality": "Nayapalli",
                "cta_text": "View Investment Plan",
                "target_url": "https://citynest.in/projects/metro-city-square",
                "ad_text": "Lock in guaranteed 9% annual rental yield with Odisha's largest upcoming commercial entertainment hub.",
                "post_type": "New Project",
                "req_status": PropertyRequestStatus.APPROVED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": True,
                "user": builder_user,
                "builder_project": bp,
            },
            {
                "title": "ExpressWay Packers & Movers - Safe Intercity Home Shifting",
                "advertiser_name": "ExpressWay Relocations Private Limited",
                "advertiser_email": "booking@expresswaymovers.in",
                "advertiser_phone": "+91 94370 88008",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.PREMIUM,
                "plan_price": Decimal("4999.00"),
                "queue_status": BannerQueueStatus.QUEUED,
                "is_pinned": False,
                "display_priority": 6,
                "target_city": "Bhubaneswar",
                "target_locality": "Patia",
                "cta_text": "Get Instant Quote",
                "target_url": "https://citynest.in/services/expressway-packers",
                "ad_text": "Zero damage guarantee with multi-layer bubble wrap & GPS-tracked enclosed container trucks.",
                "post_type": "Service Promotion",
                "req_status": PropertyRequestStatus.WAITLISTED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": False,
                "user": sp_user,
                "service_listing": sample_service,
            },
            {
                "title": "Green Meadows Organic Agro-Farmhouses & Weekend Villas",
                "advertiser_name": "EcoLiving Agro Ventures",
                "advertiser_email": "sales@ecoliving.in",
                "advertiser_phone": "+91 94370 99009",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.BASIC,
                "plan_price": Decimal("1999.00"),
                "queue_status": BannerQueueStatus.ACTIVE,
                "is_pinned": False,
                "display_priority": 0,
                "target_city": "Bhubaneswar",
                "target_locality": "Kalarahanga",
                "cta_text": "Enquire Now",
                "target_url": "https://citynest.in/projects/green-meadows",
                "ad_text": "Half-acre organic farmland plots with mango orchards and wooden cottage setup. Peaceful weekend getaway.",
                "post_type": "New Project",
                "req_status": PropertyRequestStatus.APPROVED,
                "pay_status": PropertyRequestPaymentStatus.PAID,
                "is_banner_posted": True,
                "user": builder_user,
                "builder_project": bp,
            },
            {
                "title": "Skyline Arcade Ground Floor Retail Shops & Food Court",
                "advertiser_name": "Skyline Realty Promoters",
                "advertiser_email": "info@skylinerealty.in",
                "advertiser_phone": "+91 94370 10101",
                "placement": BannerPlacement.HOMEPAGE_HERO,
                "banner_plan": BannerPlan.PREMIUM,
                "plan_price": Decimal("5499.00"),
                "queue_status": BannerQueueStatus.PAUSED,
                "is_pinned": False,
                "display_priority": 0,
                "target_city": "Bhubaneswar",
                "target_locality": "Chandrasekharpur",
                "cta_text": "Review Floorplans",
                "target_url": "https://citynest.in/commercial/skyline-arcade",
                "ad_text": "High footfall retail units on Chandrasekharpur main avenue with anchor supermarket pre-signed.",
                "post_type": "Commercial Launch",
                "req_status": PropertyRequestStatus.NEEDS_REVISION,
                "pay_status": PropertyRequestPaymentStatus.PENDING,
                "is_banner_posted": False,
                "user": builder_user,
            },
        ]

        created_ads = []
        for idx, item in enumerate(campaigns_data, start=1):
            user = item.pop("user")
            req_status = item.pop("req_status")
            pay_status = item.pop("pay_status")
            post_type = item.pop("post_type")
            is_banner_posted = item.pop("is_banner_posted")
            b_proj = item.pop("builder_project", None)
            p_list = item.pop("property_listing", None)
            s_list = item.pop("service_listing", None)

            def _seed_one_ad():
                banner = BannerCampaign.objects.filter(title=item["title"]).first()
                if not banner:
                    banner = BannerCampaign(
                        user=user,
                        advertiser_name=item["advertiser_name"],
                        advertiser_email=item["advertiser_email"],
                        advertiser_phone=item["advertiser_phone"],
                        banner_image=BANNER_SAMPLE_IMAGE,
                        placement=item["placement"],
                        banner_plan=item["banner_plan"],
                        plan_price=item["plan_price"],
                        queue_status=item["queue_status"],
                        is_pinned=item["is_pinned"],
                        display_priority=item["display_priority"],
                        target_city=item["target_city"],
                        target_locality=item["target_locality"],
                        cta_text=item["cta_text"],
                        target_url=item["target_url"],
                        ad_text=item["ad_text"],
                        alt_text=item["title"],
                        start_date=today,
                        end_date=today + timedelta(days=item.get("duration_days", 30)),
                        is_active=(item["queue_status"] == BannerQueueStatus.ACTIVE),
                        activated_at=timezone.now() if item["queue_status"] == BannerQueueStatus.ACTIVE else None,
                        queue_joined_at=timezone.now(),
                        impressions_count=1250 if item["queue_status"] == BannerQueueStatus.ACTIVE else 0,
                        clicks_count=85 if item["queue_status"] == BannerQueueStatus.ACTIVE else 0,
                    )
                    banner.save()
                    is_new = True
                else:
                    for k, v in item.items():
                        setattr(banner, k, v)
                    banner.user = user
                    banner.is_active = (item["queue_status"] == BannerQueueStatus.ACTIVE)
                    banner.save()
                    is_new = False

                explicit_req_id = f"PR-{today.year}-{1000 + idx:04d}"
                prop_req = PropertyRequest.objects.filter(title=banner.title).first()
                if not prop_req:
                    prop_req = PropertyRequest(
                        request_id=explicit_req_id,
                        title=banner.title,
                        user=user,
                        submitter_name=banner.advertiser_name,
                        submitter_email=banner.advertiser_email,
                        submitter_phone=banner.advertiser_phone,
                        post_type=post_type,
                        description=banner.ad_text,
                        city=banner.target_city,
                        locality=banner.target_locality,
                        publication_date=today,
                        status=req_status,
                        payment_status=pay_status,
                        amount_requested=banner.plan_price,
                        amount_paid=banner.plan_price if pay_status == PropertyRequestPaymentStatus.PAID else Decimal("0.00"),
                        banner_campaign=banner,
                        is_banner_posted=is_banner_posted,
                        builder_project=b_proj,
                        property_listing=p_list,
                        service_listing=s_list,
                        approved_at=timezone.now() if req_status == PropertyRequestStatus.APPROVED else None,
                        revision_notes="Please upload official BDA sanction layout plan and valid Odisha RERA registration certificate." if req_status == PropertyRequestStatus.NEEDS_REVISION else "",
                    )
                    prop_req.save()
                else:
                    prop_req.user = user
                    prop_req.status = req_status
                    prop_req.payment_status = pay_status
                    prop_req.banner_campaign = banner
                    prop_req.is_banner_posted = is_banner_posted
                    prop_req.builder_project = b_proj
                    prop_req.property_listing = p_list
                    prop_req.service_listing = s_list
                    prop_req.save()

                return banner, prop_req, is_new

            banner, prop_req, is_new = run_with_retry(_seed_one_ad)
            created_ads.append({"banner": banner, "request": prop_req})
            self.stdout.write(f"  [{'Created' if is_new else 'Updated'}] Banner #{banner.id} / {prop_req.request_id}: {banner.title[:40]}")

        return created_ads

    def _seed_bank_listings(self):
        self.stdout.write("\n-- Seeding 10 Bank Listings --")

        banks_data = [
            {
                "bank_name": "State Bank of India",
                "bank_code": "SBI",
                "loan_type": "Home Loan",
                "sub_loan_type": "Flat",
                "interest_rate": Decimal("8.50"),
                "contact_person": "Manoj Kumar Dash (Chief Manager - Home Loans)",
                "mobile_number": "+91 94370 12345",
                "email": "homeloans.sbi.bbsr@sbi.co.in",
                "eligibility": "Min Age: 21, Max Age: 65. Salaried or self-employed with minimum net monthly take-home salary of ₹25,000. CIBIL score: 700+.",
                "document_checklist": [
                    {"id": "1", "name": "Identity & Address Proof (Aadhaar & PAN)"},
                    {"id": "2", "name": "Last 3 Months Salary Slips & Form 16"},
                    {"id": "3", "name": "Last 6 Months Bank Account Statement"},
                    {"id": "4", "name": "Registered Agreement to Sale / Allotment Letter"},
                ],
                "processing_fee_text": "0.35% (Min ₹2,000, Max ₹10,000)",
                "max_tenure_years": 30,
                "max_loan_amount": Decimal("100000000.00"),
                "avg_processing_days": "3-5 Days",
                "special_offers": "Special concession of 0.05% for women borrowers",
                "is_featured": True,
            },
            {
                "bank_name": "HDFC Bank",
                "bank_code": "HDFC",
                "loan_type": "Home Loan",
                "sub_loan_type": "Land",
                "interest_rate": Decimal("8.70"),
                "contact_person": "Priyanka Mohanty (Area Credit Manager)",
                "mobile_number": "+91 98610 23456",
                "email": "priyanka.mohanty@hdfcbank.com",
                "eligibility": "Resident Indian salaried & self-employed professionals. Minimum annual net family income ₹3.5 Lakhs. CIBIL score: 720+.",
                "document_checklist": [
                    {"id": "1", "name": "KYC Documents (PAN, Aadhaar/Passport)"},
                    {"id": "2", "name": "Title Deed & Patta of Plot/Land"},
                    {"id": "3", "name": "30 Years Non-Encumbrance Certificate (EC)"},
                    {"id": "4", "name": "Last 6 Months Primary Bank Statement"},
                ],
                "processing_fee_text": "0.50% (Max ₹11,000)",
                "max_tenure_years": 25,
                "max_loan_amount": Decimal("75000000.00"),
                "avg_processing_days": "2-4 Days",
                "special_offers": "Zero documentation charges on in-principle approval",
                "is_featured": True,
            },
            {
                "bank_name": "ICICI Bank",
                "bank_code": "ICICI",
                "loan_type": "Home Loan",
                "sub_loan_type": "New House Construction",
                "interest_rate": Decimal("8.65"),
                "contact_person": "Ashok Kumar Panda (Relationship Head)",
                "mobile_number": "+91 98611 34567",
                "email": "ashok.panda@icicibank.com",
                "eligibility": "Approved building layout plan from BDA/BMC or municipal authority. Minimum monthly income ₹30,000. CIBIL score: 710+.",
                "document_checklist": [
                    {"id": "1", "name": "Sanctioned Building Plan & Construction Permit"},
                    {"id": "2", "name": "Civil Architect Detailed Construction Cost Estimate"},
                    {"id": "3", "name": "Title Deeds & Demarcation Certificate"},
                    {"id": "4", "name": "Last 2 Years ITR with Computation"},
                ],
                "processing_fee_text": "0.50% or ₹3,000 (whichever is higher)",
                "max_tenure_years": 30,
                "max_loan_amount": Decimal("100000000.00"),
                "avg_processing_days": "3-5 Days",
                "special_offers": "Pre-approved home construction credit line available",
                "is_featured": True,
            },
            {
                "bank_name": "Axis Bank",
                "bank_code": "AXIS",
                "loan_type": "Home Loan",
                "sub_loan_type": "Repair & Renovation",
                "interest_rate": Decimal("8.90"),
                "contact_person": "Smarajit Nayak (Mortgage Specialist)",
                "mobile_number": "+91 94371 45678",
                "email": "smarajit.nayak@axisbank.com",
                "eligibility": "Existing freehold or leasehold property owners with clear title. Salaried or self-employed with steady cash flow. CIBIL: 700+.",
                "document_checklist": [
                    {"id": "1", "name": "Proof of Existing Property Ownership & Tax Receipts"},
                    {"id": "2", "name": "Renovation Quotation from Certified Architect/Contractor"},
                    {"id": "3", "name": "Salary Slips (3 months) / audited P&L"},
                    {"id": "4", "name": "PAN & Address Proof"},
                ],
                "processing_fee_text": "1.00% (Min ₹10,000)",
                "max_tenure_years": 20,
                "max_loan_amount": Decimal("30000000.00"),
                "avg_processing_days": "4-6 Days",
                "special_offers": "Up to ₹50 Lakhs instant renovation loan with minimal paperwork",
                "is_featured": False,
            },
            {
                "bank_name": "Kotak Mahindra Bank",
                "bank_code": "KOTAK",
                "loan_type": "Home Loan",
                "sub_loan_type": "Loan Transfer",
                "interest_rate": Decimal("8.35"),
                "contact_person": "Subhashree Ray (Branch Head - Retail Assets)",
                "mobile_number": "+91 94372 56789",
                "email": "subhashree.ray@kotak.com",
                "eligibility": "Borrowers with active home loans in other scheduled commercial banks or HFCs with clean 12-month repayment track record without bounce. CIBIL: 750+.",
                "document_checklist": [
                    {"id": "1", "name": "Existing Bank Loan Sanction Letter"},
                    {"id": "2", "name": "List of Original Documents (LOD) from Current Lender"},
                    {"id": "3", "name": "Last 12 Months Loan Account Statement (SOA)"},
                    {"id": "4", "name": "Foreclosure / Balance Outstanding Letter"},
                ],
                "processing_fee_text": "Nil processing fee for balance transfer",
                "max_tenure_years": 30,
                "max_loan_amount": Decimal("100000000.00"),
                "avg_processing_days": "2-3 Days",
                "special_offers": "Industry-lowest 8.35% ROI on balance transfer with top-up facility",
                "is_featured": True,
            },
            {
                "bank_name": "Bank of Baroda",
                "bank_code": "BOB",
                "loan_type": "Home Loan",
                "sub_loan_type": "Top Up",
                "interest_rate": Decimal("8.60"),
                "contact_person": "Bibhu Prasad Jena (Senior Loan Officer)",
                "mobile_number": "+91 98612 67890",
                "email": "bibhu.jena@bankofbaroda.co.in",
                "eligibility": "Existing home loan borrowers seeking additional liquidity for interior finishing, furniture or personal requirements. Clean track record.",
                "document_checklist": [
                    {"id": "1", "name": "Existing Home Loan Statement showing 0 NPA"},
                    {"id": "2", "name": "Latest 3 Months Salary Slips / Updated ITR"},
                    {"id": "3", "name": "Proof of Existing Property Insurance"},
                    {"id": "4", "name": "KYC update & Application form"},
                ],
                "processing_fee_text": "0.25% (Max ₹5,000)",
                "max_tenure_years": 20,
                "max_loan_amount": Decimal("20000000.00"),
                "avg_processing_days": "2-4 Days",
                "special_offers": "Fast-track 48-hour disbursement for existing Baroda borrowers",
                "is_featured": False,
            },
            {
                "bank_name": "Punjab National Bank",
                "bank_code": "PNB",
                "loan_type": "Home Loan",
                "sub_loan_type": "Furnishing",
                "interest_rate": Decimal("8.85"),
                "contact_person": "Alok Kumar Tripathy (Territory Manager)",
                "mobile_number": "+91 94373 78901",
                "email": "alok.tripathy@pnbhousing.com",
                "eligibility": "Homeowners looking to furnish newly acquired or existing flats or villas. Minimum monthly family income ₹35,000.",
                "document_checklist": [
                    {"id": "1", "name": "Interior Designer / Furniture Vendor Quotation"},
                    {"id": "2", "name": "Possession Letter / House Purchase Receipt"},
                    {"id": "3", "name": "Last 6 Months Bank Statements"},
                    {"id": "4", "name": "Identity & Address Proof"},
                ],
                "processing_fee_text": "0.35% (Max ₹7,500)",
                "max_tenure_years": 15,
                "max_loan_amount": Decimal("15000000.00"),
                "avg_processing_days": "3-5 Days",
                "special_offers": "Combined home loan + furnishing package with rebate on interest",
                "is_featured": False,
            },
            {
                "bank_name": "Canara Bank",
                "bank_code": "CANARA",
                "loan_type": "Home Loan",
                "sub_loan_type": "Resale House/Flat",
                "interest_rate": Decimal("8.45"),
                "contact_person": "Deepak Satapathy (Divisional Manager)",
                "mobile_number": "+91 98613 89012",
                "email": "deepak.satapathy@canarabank.com",
                "eligibility": "Purchase of pre-owned ready apartments or independent houses. Maximum age of property 30 years. CIBIL score: 710+.",
                "document_checklist": [
                    {"id": "1", "name": "Chain of Title Deeds (minimum 30 years)"},
                    {"id": "2", "name": "Seller NOC and draft Sale Agreement"},
                    {"id": "3", "name": "Occupancy Certificate (OC) / BDA clearance"},
                    {"id": "4", "name": "Last 3 years ITR & 6 months bank statement"},
                ],
                "processing_fee_text": "0.50% (Min ₹1,500, Max ₹10,000)",
                "max_tenure_years": 30,
                "max_loan_amount": Decimal("80000000.00"),
                "avg_processing_days": "4-5 Days",
                "special_offers": "Zero prepayment penalty on floating rate loans",
                "is_featured": False,
            },
            {
                "bank_name": "Union Bank of India",
                "bank_code": "UBI",
                "loan_type": "Home Loan",
                "sub_loan_type": "Loan against Property",
                "interest_rate": Decimal("8.95"),
                "contact_person": "Sunil Kumar Behera (Chief Manager)",
                "mobile_number": "+91 94374 90123",
                "email": "sunil.behera@unionbankofindia.bank",
                "eligibility": "Salaried and self-employed professionals owning residential or commercial freehold property in urban/metro areas.",
                "document_checklist": [
                    {"id": "1", "name": "Original Title Deeds of Mortgaged Property"},
                    {"id": "2", "name": "Latest Property Tax Paid Receipt & Mutation Certificate"},
                    {"id": "3", "name": "Audited Financials / Balance Sheets (Last 2 Years)"},
                    {"id": "4", "name": "Bank Statement of Business / Salary Account (1 Year)"},
                ],
                "processing_fee_text": "0.50% (Max ₹15,000)",
                "max_tenure_years": 15,
                "max_loan_amount": Decimal("50000000.00"),
                "avg_processing_days": "5-7 Days",
                "special_offers": "High LTV ratio up to 65% of current market valuation",
                "is_featured": False,
            },
            {
                "bank_name": "Tata Capital Housing Finance",
                "bank_code": "TATACAP",
                "loan_type": "Home Loan",
                "sub_loan_type": "Flat",
                "interest_rate": Decimal("8.75"),
                "contact_person": "Rashmi Ranjan Mishra (Cluster Head)",
                "mobile_number": "+91 98614 01234",
                "email": "rashmi.mishra@tatacapital.com",
                "eligibility": "Quick digital in-principle approval. High loan eligibility with flexible income documentation. Min income ₹20,000/month.",
                "document_checklist": [
                    {"id": "1", "name": "Digital KYC (Aadhaar XML / DigiLocker verification)"},
                    {"id": "2", "name": "Builder Booking Receipt & Floor Allotment Letter"},
                    {"id": "3", "name": "Last 3 Months Salary Slips with Net Pay"},
                    {"id": "4", "name": "Bank Statement with salary credits"},
                ],
                "processing_fee_text": "0.50% (Max ₹8,500)",
                "max_tenure_years": 30,
                "max_loan_amount": Decimal("60000000.00"),
                "avg_processing_days": "1-3 Days",
                "special_offers": "100% digital paperless verification with door-step executive service",
                "is_featured": True,
            },
        ]

        created_listings = []
        for item in banks_data:
            bank_name = item["bank_name"]
            sub_loan_type = item["sub_loan_type"]
            rate = item["interest_rate"]

            def _seed_one_bank():
                partner = BankPartner.objects.filter(bank_name__iexact=bank_name).first()
                if not partner:
                    partner = BankPartner.objects.create(
                        bank_name=bank_name,
                        bank_code=item.get("bank_code", bank_name[:10].upper().replace(" ", "")),
                        interest_rate_min=rate,
                        interest_rate_max=rate + Decimal("0.85"),
                        processing_fee_text=item.get("processing_fee_text", "0.35% (Max ₹10,000)"),
                        max_tenure_years=item.get("max_tenure_years", 30),
                        max_loan_amount=item.get("max_loan_amount", Decimal("100000000.00")),
                        avg_processing_days=item.get("avg_processing_days", "2-4 Days"),
                        special_offers=item.get("special_offers", ""),
                        features=[
                            f"Interest rate starting from {rate}% p.a.",
                            f"Tenure up to {item.get('max_tenure_years', 30)} years",
                            item.get("special_offers", "Transparent processing"),
                            f"Disbursement timeline: {item.get('avg_processing_days', '2-4 Days')}",
                        ],
                        required_documents=[doc["name"] for doc in item.get("document_checklist", [])],
                        is_featured=item.get("is_featured", False),
                        is_active=True,
                    )
                else:
                    partner.interest_rate_min = rate
                    partner.is_featured = item.get("is_featured", False)
                    partner.is_active = True
                    partner.save()

                listing = BankListing.objects.filter(bank_name=bank_name, sub_loan_type=sub_loan_type).first()
                if not listing:
                    listing = BankListing(
                        bank_partner=partner,
                        bank_name=bank_name,
                        loan_type=item.get("loan_type", "Home Loan"),
                        sub_loan_type=sub_loan_type,
                        interest_rate=rate,
                        contact_person=item["contact_person"],
                        mobile_number=item["mobile_number"],
                        email=item["email"],
                        eligibility=item["eligibility"],
                        document_checklist=item["document_checklist"],
                        is_active=True,
                    )
                    listing.save()
                    is_new = True
                else:
                    listing.bank_partner = partner
                    listing.interest_rate = rate
                    listing.contact_person = item["contact_person"]
                    listing.mobile_number = item["mobile_number"]
                    listing.email = item["email"]
                    listing.eligibility = item["eligibility"]
                    listing.document_checklist = item["document_checklist"]
                    listing.is_active = True
                    listing.save()
                    is_new = False

                return listing, is_new

            listing, is_new = run_with_retry(_seed_one_bank)
            created_listings.append(listing)
            self.stdout.write(f"  [{'Created' if is_new else 'Updated'}] Bank Listing #{listing.id}: {listing.bank_name} - {listing.sub_loan_type} ({listing.interest_rate}%)")

        return created_listings

    def _seed_insurance_listings(self):
        self.stdout.write("\n-- Seeding 10 Insurance Listings --")

        providers_data = [
            {
                "name": "HDFC ERGO General Insurance",
                "short_name": "HDFC ERGO",
                "type": "Home Insurance",
                "sub_types": ["Home Structure", "Home Contents", "Tenant Insurance", "Natural Calamities"],
                "established": 2002,
                "headquarters": "Mumbai, Maharashtra",
                "claim_settlement_ratio": Decimal("99.50"),
                "premium_min": Decimal("2499.00"),
                "premium_max": Decimal("22000.00"),
                "coverage_min": Decimal("1500000.00"),
                "coverage_max": Decimal("50000000.00"),
                "about": "India's premier private general insurance provider offering comprehensive My:Home Insurance with lightning-fast cashless claims.",
                "long_about": "HDFC ERGO General Insurance Company is a 51:49 joint venture between HDFC Ltd and ERGO International AG. Offering innovative property coverage across structure, valuable contents, and temporary alternate accommodation with 24x7 customer support.",
                "rating": Decimal("4.90"),
                "phone": "1800-2666-400",
                "email": "care@hdfcergo.com",
                "website": "https://www.hdfcergo.com",
                "verified": True,
                "featured": True,
                "is_active": True,
                "highlights": [
                    "99.5% Claim Settlement Ratio",
                    "Cover for Floods, Earthquakes, Cyclones",
                    "Instant Cashless Survey via Video",
                    "Alternate Accommodation Reimbursement up to ₹5 Lakhs",
                ],
                "plans": [
                    {
                        "name": "Home Shield Classic",
                        "coverageAmount": "₹25 Lakhs (Structure + Contents)",
                        "annualPremium": "₹2,499 / yr",
                        "keyFeatures": [
                            "Fire & Lightning Protection",
                            "Earthquake & Cyclone Cover",
                            "Burglary & Housebreaking",
                            "Jewellery in Safe Cover",
                        ],
                    },
                    {
                        "name": "Home Shield Platinum",
                        "coverageAmount": "₹1 Crore (All-Risk Cover)",
                        "annualPremium": "₹8,999 / yr",
                        "keyFeatures": [
                            "Full Structure Rebuilding Guarantee",
                            "High-value Electronics & Art",
                            "Public Liability Cover up to ₹25L",
                            "Emergency Home Assistance Included",
                        ],
                    },
                ],
                "coverage_types": [
                    "Fire, Lightning & Explosion",
                    "Earthquake & Subsidence",
                    "Floods, Inundation & Cyclones",
                    "Burglary, Housebreaking & Theft",
                    "Terrorism Cover (Optional)",
                    "Public Liability to Third Parties",
                ],
                "exclusions": [
                    "Wilful negligence or intentional damage",
                    "Normal wear, tear & gradual deterioration",
                    "War, invasion & nuclear radioactive contamination",
                    "Loss of cash/currency notes exceeding policy sub-limit",
                ],
                "awards": [
                    "Best General Insurer of the Year — BFSI Excellence Awards 2023",
                    "Golden Peacock Award for Risk Management",
                ],
            },
            {
                "name": "ICICI Lombard General Insurance",
                "short_name": "ICICI Lombard",
                "type": "Home Insurance",
                "sub_types": ["Complete Home Protect", "Structure Only", "Tenant Belongings", "Electronic Equipment Cover"],
                "established": 2001,
                "headquarters": "Mumbai, Maharashtra",
                "claim_settlement_ratio": Decimal("98.75"),
                "premium_min": Decimal("1999.00"),
                "premium_max": Decimal("28000.00"),
                "coverage_min": Decimal("1000000.00"),
                "coverage_max": Decimal("75000000.00"),
                "about": "Leading private property insurer with AI-powered instant claim inspection and multi-year coverage discounts.",
                "long_about": "ICICI Lombard offers robust Home Insurance products tailored for homeowners and tenants alike. With policy terms extending up to 10 years and discounts up to 50% for long-term protection, it protects your dream home against natural and man-made disasters.",
                "rating": Decimal("4.85"),
                "phone": "1800-2666",
                "email": "customersupport@icicilombard.com",
                "website": "https://www.icicilombard.com",
                "verified": True,
                "featured": True,
                "is_active": True,
                "highlights": [
                    "98.75% CSR across retail property claims",
                    "Up to 50% discount on 10-year policy terms",
                    "AI InstaSpect video claim settlement",
                    "Valuable art & appliances covered without bill requirements",
                ],
                "plans": [
                    {
                        "name": "Home Secure Starter",
                        "coverageAmount": "₹15 Lakhs",
                        "annualPremium": "₹1,999 / yr",
                        "keyFeatures": [
                            "Building Structure Cover",
                            "Fire & Storm Protection",
                            "Debris Removal Expenses",
                        ],
                    },
                    {
                        "name": "Total Home Protect Plus",
                        "coverageAmount": "₹50 Lakhs",
                        "annualPremium": "₹5,499 / yr",
                        "keyFeatures": [
                            "Structure + Interior Fittings",
                            "Electrical Breakdown of Appliances",
                            "Loss of Rent Protection",
                            "24/7 Plumber & Electrician Assist",
                        ],
                    },
                ],
                "coverage_types": [
                    "Building Structure & Boundary Walls",
                    "Interior Fittings, Flooring & Kitchen Cabinets",
                    "Home Appliances Electrical Breakdown",
                    "Riots, Strikes & Malicious Damage",
                    "Water Pipe Bursting & Overflowing Tanks",
                ],
                "exclusions": [
                    "Unoccupied home for more than 30 consecutive days without prior notice",
                    "Mysterious disappearance of personal effects",
                    "Defective design or workmanship",
                ],
                "awards": [
                    "Digital Insurer of the Year — Asia Insurance Industry Awards",
                    "Brand of the Decade — Property & Casualty 2023",
                ],
            },
            {
                "name": "Bajaj Allianz General Insurance",
                "short_name": "Bajaj Allianz",
                "type": "Home Insurance",
                "sub_types": ["My Home Insurance", "Bharat Griha Raksha", "Tenants Package", "Villa & Bungalow Cover"],
                "established": 2001,
                "headquarters": "Pune, Maharashtra",
                "claim_settlement_ratio": Decimal("98.20"),
                "premium_min": Decimal("2200.00"),
                "premium_max": Decimal("32000.00"),
                "coverage_min": Decimal("1200000.00"),
                "coverage_max": Decimal("60000000.00"),
                "about": "Caringly Yours — trusted home insurance with digital claim approval and hassle-free domestic servant liability.",
                "long_about": "Bajaj Allianz General Insurance is a joint venture between Bajaj Finserv Limited and Allianz SE. Their My Home Insurance plan features customizable sum insured options, agreed value basis for flats, and round-the-clock emergency assistance.",
                "rating": Decimal("4.80"),
                "phone": "1800-209-5858",
                "email": "bagichelp@bajajallianz.co.in",
                "website": "https://www.bajajallianz.com",
                "verified": True,
                "featured": True,
                "is_active": True,
                "highlights": [
                    "98.20% Claim Settlement Ratio",
                    "Agreed Value basis for apartment owners",
                    "Domestic staff medical liability included",
                    "Fast settlement via Motor/Home OTS App",
                ],
                "plans": [
                    {
                        "name": "Bharat Griha Raksha Standard",
                        "coverageAmount": "₹30 Lakhs",
                        "annualPremium": "₹2,750 / yr",
                        "keyFeatures": [
                            "Standard IRDAI Compliant",
                            "Structure + 20% Auto Content Cover",
                            "Architect & Surveyor Fees Included",
                        ],
                    },
                    {
                        "name": "My Home All-Risk Elite",
                        "coverageAmount": "₹1.5 Crores",
                        "annualPremium": "₹12,500 / yr",
                        "keyFeatures": [
                            "Worldwide Baggage & Laptop Cover",
                            "Fine Arts & Antiques Cover",
                            "Keys & Lock Replacement",
                            "Tenant Alternate Rent Allowance",
                        ],
                    },
                ],
                "coverage_types": [
                    "Bush Fire & Forest Fire",
                    "Landslide & Rockslide",
                    "Impact Damage by Aircraft/Vehicles",
                    "Bursting of Pipes & Water Tanks",
                    "Accidental Damage to Sanitary Ware",
                ],
                "exclusions": [
                    "Manufacturing defects under warranty",
                    "Routine maintenance costs",
                    "Illegal property encroachments or unauthorized construction",
                ],
                "awards": [
                    "Best Customer Centric Insurer — Mint BFSI Summit",
                    "Dun & Bradstreet BFSI Award 2023",
                ],
            },
            {
                "name": "Tata AIG General Insurance",
                "short_name": "Tata AIG",
                "type": "Home Insurance",
                "sub_types": ["Home Secure", "InstaHome", "High-Net-Worth Residential", "Fire & Special Perils"],
                "established": 2001,
                "headquarters": "Mumbai, Maharashtra",
                "claim_settlement_ratio": Decimal("97.90"),
                "premium_min": Decimal("2100.00"),
                "premium_max": Decimal("35000.00"),
                "coverage_min": Decimal("1500000.00"),
                "coverage_max": Decimal("100000000.00"),
                "about": "With the trusted legacy of Tata, offering comprehensive home protection with zero depreciation add-on options.",
                "long_about": "Tata AIG combines the strength and reputation of Tata Sons with American International Group (AIG). It provides specialized residential policies with high limits, swift digital surveyor dispatch, and complete interior reinstatement guarantees.",
                "rating": Decimal("4.82"),
                "phone": "1800-266-7780",
                "email": "customersupport@tataaig.com",
                "website": "https://www.tataaig.com",
                "verified": True,
                "featured": True,
                "is_active": True,
                "highlights": [
                    "97.90% Claim Settlement Ratio",
                    "Zero Depreciation option on electronic items",
                    "Protection for landscaped gardens & solar panels",
                    "Reinstatement Value clause ensures new replacement",
                ],
                "plans": [
                    {
                        "name": "Tata AIG InstaHome",
                        "coverageAmount": "₹20 Lakhs",
                        "annualPremium": "₹2,100 / yr",
                        "keyFeatures": [
                            "Paperless Instant Activation",
                            "Fire & Natural Disaster Cover",
                            "Appliance breakdown up to ₹2 Lakhs",
                        ],
                    },
                    {
                        "name": "Tata AIG Home Secure Luxury",
                        "coverageAmount": "₹2 Crores",
                        "annualPremium": "₹16,800 / yr",
                        "keyFeatures": [
                            "High-End Architecture Rebuilding",
                            "Solar Rooftop Panel Insurance",
                            "Valuable Jewelry in Bank Locker & Home",
                            "Worldwide Laptop & Mobile Cover",
                        ],
                    },
                ],
                "coverage_types": [
                    "Earthquake & Tsunami",
                    "Cyclone, Storm, Tempest & Flood",
                    "Riot, Strike & Malicious Damage",
                    "Theft & Burglary with forcible entry",
                    "Solar Inverter & Rooftop Panel Damage",
                ],
                "exclusions": [
                    "Pre-existing structural flaws",
                    "Gradual moisture seepage & dampness",
                    "Loss caused by intentional non-adherence to fire safety",
                ],
                "awards": [
                    "Superbrands India 2023",
                    "Claims Excellence Award — ASSOCHAM Insurance Awards",
                ],
            },
            {
                "name": "SBI General Insurance",
                "short_name": "SBI General",
                "type": "Home Insurance",
                "sub_types": ["Griha Raksha", "Simple Home Insurance", "Long Term Home", "Loan Shield"],
                "established": 2009,
                "headquarters": "Mumbai, Maharashtra",
                "claim_settlement_ratio": Decimal("96.80"),
                "premium_min": Decimal("1750.00"),
                "premium_max": Decimal("20000.00"),
                "coverage_min": Decimal("1000000.00"),
                "coverage_max": Decimal("50000000.00"),
                "about": "India's largest public sector banking group partner providing budget-friendly home insurance with seamless bank branch linkage.",
                "long_about": "SBI General Insurance brings trust, pan-India reach, and transparent claim settlement. Seamlessly linked to SBI Home Loan borrowers and open to all homeowners with nominal rates and long tenure options up to 30 years.",
                "rating": Decimal("4.75"),
                "phone": "1800-102-1111",
                "email": "customer.care@sbigeneral.in",
                "website": "https://www.sbigeneral.in",
                "verified": True,
                "featured": False,
                "is_active": True,
                "highlights": [
                    "96.80% Claim Settlement Ratio",
                    "Special discount for SBI Home Loan customers",
                    "Long-term policy up to 30 years",
                    "Doorstep claim survey in tier 1 & 2 cities",
                ],
                "plans": [
                    {
                        "name": "SBI Griha Raksha Essential",
                        "coverageAmount": "₹20 Lakhs",
                        "annualPremium": "₹1,750 / yr",
                        "keyFeatures": [
                            "Structural Fire Protection",
                            "Flood & Lightning Cover",
                            "Standard Excess: Nil on base cover",
                        ],
                    },
                    {
                        "name": "SBI Griha Raksha Comprehensive",
                        "coverageAmount": "₹60 Lakhs",
                        "annualPremium": "₹5,200 / yr",
                        "keyFeatures": [
                            "Structure + Contents Complete",
                            "Electric Short-Circuit Protection",
                            "Cover for compound walls and gates",
                            "Emergency repair cash allowance",
                        ],
                    },
                ],
                "coverage_types": [
                    "Fire, Explosion & Implosion",
                    "Storm, Cyclone & Inundation",
                    "Earthquake & Rockslide",
                    "Impact damage by rail/road vehicles",
                    "Bursting of water apparatus",
                ],
                "exclusions": [
                    "Unauthorised alterations without structural certificate",
                    "Damage due to war or nuclear hazards",
                    "Wear and tear over time",
                ],
                "awards": [
                    "Excellence in Rural & Semi-Urban Insurance Outreach",
                    "PSU Banking Financial Services Summit Award",
                ],
            },
            {
                "name": "Star Health & Allied Insurance",
                "short_name": "Star Allied General",
                "type": "Home Insurance",
                "sub_types": ["Family Home Shield", "Property & Health Bundle", "Accident & Structure Guard"],
                "established": 2006,
                "headquarters": "Chennai, Tamil Nadu",
                "claim_settlement_ratio": Decimal("95.80"),
                "premium_min": Decimal("2300.00"),
                "premium_max": Decimal("24000.00"),
                "coverage_min": Decimal("1000000.00"),
                "coverage_max": Decimal("40000000.00"),
                "about": "Renowned insurer offering integrated family protection including dwelling structure, home contents, and resident accidental health cover.",
                "long_about": "Star Health & Allied provides combined protection packages ensuring your home structure and the family living inside it are both safeguarded with high claim reliability and empathetic customer service.",
                "rating": Decimal("4.70"),
                "phone": "1800-425-2255",
                "email": "support@starhealth.in",
                "website": "https://www.starhealth.in",
                "verified": True,
                "featured": False,
                "is_active": True,
                "highlights": [
                    "95.80% Claim Settlement Ratio",
                    "Unique home structure + family health accident rider",
                    "Quick digital document verification",
                    "Dedicated helpline for senior citizen homeowners",
                ],
                "plans": [
                    {
                        "name": "Star Family Living Guard",
                        "coverageAmount": "₹25 Lakhs",
                        "annualPremium": "₹2,300 / yr",
                        "keyFeatures": [
                            "Home Structure Protection",
                            "Personal Accident Cover for Family",
                            "Debris Clearance Reimbursement",
                        ],
                    },
                    {
                        "name": "Star Ultra Home Shield",
                        "coverageAmount": "₹75 Lakhs",
                        "annualPremium": "₹6,900 / yr",
                        "keyFeatures": [
                            "Full Dwelling & Outbuildings Cover",
                            "Valuable Household Electronics",
                            "Terrorism & Riot Coverage",
                            "Temporary Housing allowance",
                        ],
                    },
                ],
                "coverage_types": [
                    "Fire & Lightning",
                    "Subsidence & Landslide",
                    "Cyclone & Typhoon",
                    "Theft with break-in evidence",
                    "Personal Accident inside insured premises",
                ],
                "exclusions": [
                    "Loss due to illegal activities",
                    "Self-inflicted destruction",
                    "Depreciation on aging wooden fixtures unless specified",
                ],
                "awards": [
                    "Outstanding Claim Service Recognition — FICCI Insurance Summit",
                    "Most Trusted Healthcare & Property Brand",
                ],
            },
            {
                "name": "Reliance General Insurance",
                "short_name": "Reliance General",
                "type": "Home Insurance",
                "sub_types": ["Reliance Bharat Griha Raksha", "Home Infinity", "Tenant Care", "Appliance Guard"],
                "established": 2000,
                "headquarters": "Mumbai, Maharashtra",
                "claim_settlement_ratio": Decimal("97.40"),
                "premium_min": Decimal("1850.00"),
                "premium_max": Decimal("26000.00"),
                "coverage_min": Decimal("1000000.00"),
                "coverage_max": Decimal("65000000.00"),
                "about": "Instant digital issuance in 2 minutes with paperless photo claims and zero mandatory surveyor visit for claims under ₹50,000.",
                "long_about": "Reliance General Insurance offers one of the most tech-forward residential property covers in India. With 'Home Infinity' and 'Live Video Claim' integration, settling damages from storm, burst pipes, or fire is done rapidly.",
                "rating": Decimal("4.78"),
                "phone": "1800-3009",
                "email": "rgicl.services@relianceada.com",
                "website": "https://www.reliancegeneral.co.in",
                "verified": True,
                "featured": False,
                "is_active": True,
                "highlights": [
                    "97.40% Claim Settlement Ratio",
                    "2-minute instant digital policy issuance",
                    "Express claim settlement for damages under ₹50,000",
                    "Option for 5-year and 10-year lock-in discounts",
                ],
                "plans": [
                    {
                        "name": "Reliance Home Starter",
                        "coverageAmount": "₹20 Lakhs",
                        "annualPremium": "₹1,850 / yr",
                        "keyFeatures": [
                            "Structure Fire & Allied Perils",
                            "Earthquake Cover",
                            "Instant PDF Policy on WhatsApp",
                        ],
                    },
                    {
                        "name": "Reliance Home Infinity Deluxe",
                        "coverageAmount": "₹80 Lakhs",
                        "annualPremium": "₹7,200 / yr",
                        "keyFeatures": [
                            "Structure + ₹20L Content Cover",
                            "Portable Electronics covered pan-India",
                            "Pedigree Pet cover & Public Liability",
                            "Loss of Rent allowance up to 12 months",
                        ],
                    },
                ],
                "coverage_types": [
                    "Fire & Explosion",
                    "Storm, Cyclone & Flash Floods",
                    "Burglary & Housebreaking",
                    "Riot & Malicious Damage",
                    "Electronic & Mechanical Breakdown of Appliances",
                ],
                "exclusions": [
                    "Unattended dwelling beyond 60 days without intimation",
                    "Loss of gold bullions or unbounded cash",
                    "Coastal erosion by standard sea action",
                ],
                "awards": [
                    "General Insurance Company of the Year — India Insurance Summit 2023",
                    "Best Tech-driven Claims Platform",
                ],
            },
            {
                "name": "New India Assurance Co. Ltd.",
                "short_name": "New India Assurance",
                "type": "Home Insurance",
                "sub_types": ["Householder Insurance", "Standard Fire & Special Perils", "Baggage & Jewellery Section"],
                "established": 1919,
                "headquarters": "Mumbai, Maharashtra",
                "claim_settlement_ratio": Decimal("95.20"),
                "premium_min": Decimal("1600.00"),
                "premium_max": Decimal("22000.00"),
                "coverage_min": Decimal("1000000.00"),
                "coverage_max": Decimal("80000000.00"),
                "about": "India's premier Government of India-owned multinational general insurance giant with over a century of financial rock-solid stability.",
                "long_about": "Founded by Sir Dorabji Tata in 1919 and nationalized in 1973, New India Assurance is the largest public sector non-life insurer in India with highest domestic market share and exceptional solvency reserves.",
                "rating": Decimal("4.72"),
                "phone": "1800-209-1415",
                "email": "customercare@newindia.co.in",
                "website": "https://www.newindia.co.in",
                "verified": True,
                "featured": False,
                "is_active": True,
                "highlights": [
                    "Government of India Enterprise with AAA financial rating",
                    "105+ years of institutional heritage and financial strength",
                    "Lowest policy cancellation rate in the industry",
                    "Very low premium tariffs for independent bungalows and flats",
                ],
                "plans": [
                    {
                        "name": "New India Householder Policy",
                        "coverageAmount": "₹20 Lakhs",
                        "annualPremium": "₹1,600 / yr",
                        "keyFeatures": [
                            "Structure + Basic Furniture",
                            "Fire, Strike, Cyclone, Flood",
                            "Low Deductibles",
                        ],
                    },
                    {
                        "name": "New India Platinum Dwelling",
                        "coverageAmount": "₹70 Lakhs",
                        "annualPremium": "₹5,400 / yr",
                        "keyFeatures": [
                            "Comprehensive Building Protection",
                            "Burglary & Theft",
                            "Pedal Cycles & Domestic Appliances",
                            "Public Liability Cover",
                        ],
                    },
                ],
                "coverage_types": [
                    "Fire & Lightning",
                    "Flood, Cyclone & Inundation",
                    "Earthquake (Zone II, III, IV, V)",
                    "Aircraft damage & missile testing operations",
                    "Theft & Housebreaking",
                ],
                "exclusions": [
                    "War and warlike operations",
                    "Nuclear contamination",
                    "Normal wear and tear or dampness",
                ],
                "awards": [
                    "A- (Excellent) Financial Strength Rating by AM Best",
                    "ET Iconic Brand of India 2023",
                ],
            },
            {
                "name": "Oriental Insurance Company",
                "short_name": "Oriental Insurance",
                "type": "Home Insurance",
                "sub_types": ["Householder Insurance", "Griha Raksha", "Tenant Fire Insurance"],
                "established": 1947,
                "headquarters": "New Delhi, Delhi",
                "claim_settlement_ratio": Decimal("94.60"),
                "premium_min": Decimal("1650.00"),
                "premium_max": Decimal("21000.00"),
                "coverage_min": Decimal("1000000.00"),
                "coverage_max": Decimal("50000000.00"),
                "about": "Trusted Central Public Sector Undertaking providing budget-friendly and dependable home and household goods insurance across India.",
                "long_about": "The Oriental Insurance Company Ltd is a leading public sector non-life insurer established in 1947. Operating hundreds of branch offices in Odisha and across India, Oriental provides reliable property underwriting with specialized coverage for rural and urban houses.",
                "rating": Decimal("4.65"),
                "phone": "1800-118-485",
                "email": "csd@orientalinsurance.co.in",
                "website": "https://www.orientalinsurance.org.in",
                "verified": True,
                "featured": False,
                "is_active": True,
                "highlights": [
                    "Wholly owned Government of India Enterprise",
                    "Affordable premium rates with transparent clauses",
                    "Pan-Odisha claim survey network",
                    "Covers rural houses, independent villas & modern high-rises",
                ],
                "plans": [
                    {
                        "name": "Oriental Griha Raksha",
                        "coverageAmount": "₹25 Lakhs",
                        "annualPremium": "₹1,650 / yr",
                        "keyFeatures": [
                            "Structure & Outbuilding Coverage",
                            "Cyclone & Tidal Wave Protection",
                            "Low excess of ₹1,000",
                        ],
                    },
                    {
                        "name": "Oriental Total Householder",
                        "coverageAmount": "₹50 Lakhs",
                        "annualPremium": "₹4,100 / yr",
                        "keyFeatures": [
                            "Structure + Contents + Valuables",
                            "Electrical breakdown of fridge/TV/AC",
                            "Plate glass breakage cover",
                            "Baggage in transit",
                        ],
                    },
                ],
                "coverage_types": [
                    "Fire, Lightning & Explosion",
                    "Cyclone, Hurricane, Tornado & Flood",
                    "Earthquake Shock",
                    "Riot & Malicious Intention",
                    "Water apparatus leakage",
                ],
                "exclusions": [
                    "Willful destruction by owner",
                    "Gradual structural foundation settlement",
                    "Seepage through roof joints without storm damage",
                ],
                "awards": [
                    "Leadership in Public Sector Property Underwriting 2023",
                    "National Golden Peacock National Quality Award",
                ],
            },
            {
                "name": "Go Digit General Insurance",
                "short_name": "Digit Insurance",
                "type": "Home Insurance",
                "sub_types": ["Digit Home Comfort", "Tenant Essentials", "Structure Guard", "Appliance & Gizmo Protection"],
                "established": 2017,
                "headquarters": "Bengaluru, Karnataka",
                "claim_settlement_ratio": Decimal("97.20"),
                "premium_min": Decimal("1950.00"),
                "premium_max": Decimal("25000.00"),
                "coverage_min": Decimal("1000000.00"),
                "coverage_max": Decimal("50000000.00"),
                "about": "Modern insurtech making home insurance super simple with zero hard paperwork, 100% smartphone self-inspection, and zero jargon.",
                "long_about": "Go Digit General Insurance backed by Fairfax Financial is an agile digital-first insurance company. With easy-to-understand terms, zero hardcopy documents, and super-fast video self-surveys, Digit protects your home structure, furnishings, and high-tech gadgets effortlessly.",
                "rating": Decimal("4.88"),
                "phone": "1800-258-4242",
                "email": "hello@godigit.com",
                "website": "https://www.godigit.com",
                "verified": True,
                "featured": True,
                "is_active": True,
                "highlights": [
                    "97.20% Claim Settlement Ratio",
                    "100% Smartphone-based self-inspection video claims",
                    "Zero physical paperwork required",
                    "Customizable structure and contents sum insured with zero hidden clauses",
                ],
                "plans": [
                    {
                        "name": "Digit Home Shield Basic",
                        "coverageAmount": "₹20 Lakhs",
                        "annualPremium": "₹1,950 / yr",
                        "keyFeatures": [
                            "Direct Phone Claims",
                            "Fire, Lightning & Floods",
                            "No deduction for salvage on small claims",
                        ],
                    },
                    {
                        "name": "Digit Smart Home All-In",
                        "coverageAmount": "₹75 Lakhs",
                        "annualPremium": "₹6,800 / yr",
                        "keyFeatures": [
                            "All-Risk Building & Gadgets Cover",
                            "Work-from-Home Setup & Monitored Security",
                            "Alternate Accommodation ₹3L",
                            "Accidental Liquid Damage to Appliances",
                        ],
                    },
                ],
                "coverage_types": [
                    "Fire, Smoke & Implosion",
                    "Storm, Cyclone & Rain Flooding",
                    "Earthquake & Landslide",
                    "Burglary & Housebreaking",
                    "Appliance Breakdown & Surge Damage",
                ],
                "exclusions": [
                    "Normal wear and tear or manufacturing defect",
                    "Cost of regular repair or cleaning",
                    "Unoccupied premises without notice over 45 days",
                ],
                "awards": [
                    "Asia's Best Insurtech Company of the Year 2022 & 2023",
                    "CB Insights Global Fintech 250",
                ],
            },
        ]

        created_providers = []
        for item in providers_data:
            name = item["name"]

            def _seed_one_provider():
                provider = InsuranceProvider.objects.filter(name=name).first()
                if not provider:
                    provider = InsuranceProvider.objects.filter(short_name=item["short_name"]).first()

                if not provider:
                    provider = InsuranceProvider(
                        name=name,
                        short_name=item["short_name"],
                        type=item.get("type", "Home Insurance"),
                        sub_types=item.get("sub_types", ["Home Insurance", "Structure Protection"]),
                        established=item.get("established"),
                        headquarters=item.get("headquarters", ""),
                        claim_settlement_ratio=item["claim_settlement_ratio"],
                        premium_min=item["premium_min"],
                        premium_max=item["premium_max"],
                        coverage_min=item["coverage_min"],
                        coverage_max=item["coverage_max"],
                        about=item["about"],
                        long_about=item["long_about"],
                        verified=item.get("verified", True),
                        featured=item.get("featured", False),
                        is_active=True,
                        rating=item.get("rating", Decimal("4.80")),
                        phone=item.get("phone", "1800-200-100"),
                        email=item.get("email", ""),
                        website=item.get("website", ""),
                        highlights=item.get("highlights", []),
                        plans=item.get("plans", []),
                        coverage_types=item.get("coverage_types", []),
                        exclusions=item.get("exclusions", []),
                        awards=item.get("awards", []),
                    )
                    provider.save()
                    is_new = True
                else:
                    for k, v in item.items():
                        setattr(provider, k, v)
                    provider.is_active = True
                    provider.save()
                    is_new = False

                return provider, is_new

            provider, is_new = run_with_retry(_seed_one_provider)
            created_providers.append(provider)
            self.stdout.write(f"  [{'Created' if is_new else 'Updated'}] Insurance Provider #{provider.id}: {provider.name} (CSR {provider.claim_settlement_ratio}%)")

        return created_providers

    def _seed_articles(self):
        self.stdout.write("\n-- Seeding 10 Content Management Articles --")

        # 1. Ensure core Hot Topics exist
        topics_data = [
            {"title": "Smart City Bhubaneswar", "icon_name": "building", "description": "Urban development, smart infrastructure, and transit corridors."},
            {"title": "Real Estate Market Trends", "icon_name": "trending-up", "description": "Price indices, demand patterns, and quarterly micro-market forecasts."},
            {"title": "Legal & RERA Advisory", "icon_name": "shield-check", "description": "Regulatory updates, land registration rules, and buyer protection guidelines."},
            {"title": "Home Loan & Finance Guide", "icon_name": "calculator", "description": "Interest rate trends, EMI savings strategies, and banking policies."},
            {"title": "Sustainable Living & Design", "icon_name": "leaf", "description": "Green architecture, energy efficiency, and modern interior innovations."},
        ]
        hot_topics = {}
        for td in topics_data:
            def _create_topic():
                t, _ = HotTopic.objects.get_or_create(
                    title=td["title"],
                    defaults={
                        "icon_name": td["icon_name"],
                        "description": td["description"],
                        "is_active": True,
                    }
                )
                return t
            hot_topics[td["title"]] = run_with_retry(_create_topic)

        smart_city_topic = hot_topics.get("Smart City Bhubaneswar")
        trends_topic = hot_topics.get("Real Estate Market Trends")
        legal_topic = hot_topics.get("Legal & RERA Advisory")
        finance_topic = hot_topics.get("Home Loan & Finance Guide")
        design_topic = hot_topics.get("Sustainable Living & Design")

        articles_data = [
            {
                "title": "Bhubaneswar Metro Phase 1: Real Estate Demand Surges 35% Along Trisulia-Airport Corridor",
                "category": NewsCategory.INFRASTRUCTURE,
                "hot_topic": smart_city_topic,
                "description": "With civil contracts awarded for the 26-station automated metro corridor linking Biju Patnaik International Airport to Trisulia, property inquiries along Nandankanan Road and Patia have surged by over 35% in 2026.",
                "excerpt": "Metro Phase 1 construction accelerates residential and commercial property appreciation across key Bhubaneswar micro-markets.",
                "content": "The Bhubaneswar Metro Rail Corporation's ₹6,255 Crore capital project is driving major developer investments and high-density transit-oriented developments (TOD). Prime areas like Patia, Jaydev Vihar, and Trisulia are witnessing record high rental demand.",
                "news_link": "https://economictimes.indiatimes.com/infrastructure/bhubaneswar-metro-phase-1-impact-on-realty/articleshow/108920112.cms",
                "author_name": "CityNest Infrastructure Desk",
                "author_role": "Urban Transit Analyst",
                "read_time": "4 min read",
                "read_time_minutes": 4,
                "views_count": 3420,
                "likes_count": 185,
                "tags": ["Metro", "Bhubaneswar", "Infrastructure", "Patia", "Transit"],
                "status": "published",
                "is_featured": True,
                "is_trending": True,
            },
            {
                "title": "Odisha RERA Tightens Escrow Rules to Safeguard Homebuyer Deposits",
                "category": NewsCategory.LEGAL_POLICY,
                "hot_topic": legal_topic,
                "description": "Odisha Real Estate Regulatory Authority (ORERA) has mandated strict quarterly audited escrow compliance for all ongoing multi-tower residential developments to prevent fund diversion.",
                "excerpt": "ORERA introduces stringent 70% project escrow accounting checks to protect homebuyer investments and guarantee handover timelines.",
                "content": "Under the new directives, developers in Bhubaneswar, Cuttack, and Puri must submit third-party chartered accountant certifications verifying that 70% of collections remain strictly segregated for construction milestones.",
                "news_link": "https://www.thehindu.com/news/national/other-states/odisha-rera-mandates-strict-quarterly-escrow-audits/article67891234.ece",
                "author_name": "Adv. Ananya Mohapatra",
                "author_role": "Legal & Compliance Lead",
                "read_time": "5 min read",
                "read_time_minutes": 5,
                "views_count": 2150,
                "likes_count": 120,
                "tags": ["RERA", "Odisha", "Legal", "Homebuyers", "RealEstateRules"],
                "status": "published",
                "is_featured": True,
                "is_trending": False,
            },
            {
                "title": "Patia & Pahala Emerge as Prime Growth Corridors for Luxury Villas and Tech Parks",
                "category": NewsCategory.MARKET_TRENDS,
                "hot_topic": trends_topic,
                "description": "Strategic proximity to Infocity IT parks, AIIMS, and the NH-16 highway has positioned Patia and Pahala as top investment destinations with sustained 12% year-on-year capital appreciation.",
                "excerpt": "Comprehensive 2026 market intelligence report on Bhubaneswar's most in-demand residential and commercial growth pockets.",
                "content": "Buyer preferences have shifted sharply towards integrated gated duplex communities and high-rise apartments equipped with clubhouses, EV charging bays, and fiber-to-home setups across northern and eastern Bhubaneswar.",
                "news_link": "https://www.moneycontrol.com/real-estate/patia-pahala-bhubaneswar-realty-growth-corridors-article-1234567.html",
                "author_name": "Rajesh K. Das",
                "author_role": "Principal Real Estate Consultant",
                "read_time": "6 min read",
                "read_time_minutes": 6,
                "views_count": 4100,
                "likes_count": 240,
                "tags": ["Patia", "Pahala", "LuxuryVillas", "MarketReport", "Investment"],
                "status": "published",
                "is_featured": True,
                "is_trending": True,
            },
            {
                "title": "RBI Repo Rate Pause: How Home Loan Borrowers Can Lock in Sub-8.5% Interest Rates",
                "category": NewsCategory.FINANCE_LOANS,
                "hot_topic": finance_topic,
                "description": "Following the Reserve Bank of India's monetary policy stance, major banks including SBI, Kotak, and Canara Bank are offering special home loan rate concessions for high-CIBIL borrowers.",
                "excerpt": "Expert guidance on comparing MCLR vs repo-linked lending rates (EBLR) to optimize home loan EMIs and save up to ₹4 Lakhs on interest.",
                "content": "Financial planners advise borrowers with credit scores of 750+ to negotiate balance transfers or top-up facilities, which currently range between 8.35% and 8.65% with zero upfront processing fees on selected festival windows.",
                "news_link": "https://www.livemint.com/money/personal-finance/rbi-rate-decision-best-home-loan-interest-rates-in-2026-11709823456789.html",
                "author_name": "Sunil K. Patnaik",
                "author_role": "Mortgage & Banking Specialist",
                "read_time": "4 min read",
                "read_time_minutes": 4,
                "views_count": 2890,
                "likes_count": 165,
                "tags": ["HomeLoans", "InterestRates", "Banking", "RBI", "EMICalculator"],
                "status": "published",
                "is_featured": False,
                "is_trending": True,
            },
            {
                "title": "BDA Master Plan 2030: 15 New Townships & Green Eco-Zones Approved in Outer Bhubaneswar",
                "category": NewsCategory.INFRASTRUCTURE,
                "hot_topic": smart_city_topic,
                "description": "Bhubaneswar Development Authority (BDA) has notified comprehensive zonal plans incorporating smart drainage, solar-powered public transit corridors, and planned residential enclaves.",
                "excerpt": "BDA outlines master development roadmap unlocking 10,000+ acres for sustainable housing and social infrastructure.",
                "content": "The plan establishes dedicated green buffer corridors, wide arterial roads, multi-speciality hospital zones, and university hubs extending towards Jatni, Khordha, and Chandaka peripheral belts.",
                "news_link": "https://timesofindia.indiatimes.com/city/bhubaneswar/bda-unveils-master-plan-2030-with-15-smart-townships/articleshow/109823451.cms",
                "author_name": "CityNest Infrastructure Desk",
                "author_role": "Urban Planning Editor",
                "read_time": "5 min read",
                "read_time_minutes": 5,
                "views_count": 3670,
                "likes_count": 198,
                "tags": ["BDA", "Township", "SmartCity", "UrbanPlanning", "Odisha"],
                "status": "published",
                "is_featured": False,
                "is_trending": False,
            },
            {
                "title": "First-Time Homebuyer Checklist: 7 Legal Due Diligence Documents You Must Verify",
                "category": NewsCategory.INVESTMENT,
                "hot_topic": legal_topic,
                "description": "Before signing any property agreement, buyers must examine the 30-year non-encumbrance certificate, mutation patta, sanctioned layout approval, and builder fire-safety NOC.",
                "excerpt": "Avoid costly property disputes with CityNest's essential 7-point legal verification guide for freehold land and apartment purchases.",
                "content": "A rigorous title check spanning 30 years ensures clear succession and unencumbered ownership. Always insist on seeing the registered Mother Deed, BDA sanction blueprint, and municipal revenue tax receipts.",
                "news_link": "https://www.business-standard.com/real-estate/essential-property-due-diligence-guide-for-homebuyers-124031500234_1.html",
                "author_name": "Adv. Smruti Rekha Jena",
                "author_role": "Property Title Examiner",
                "read_time": "7 min read",
                "read_time_minutes": 7,
                "views_count": 5120,
                "likes_count": 310,
                "tags": ["DueDiligence", "BuyerGuide", "LegalDocs", "TitleVerification", "Patta"],
                "status": "published",
                "is_featured": True,
                "is_trending": False,
            },
            {
                "title": "Green Building Revolution: Why IGBC-Certified Homes Save 30% on Energy Bills",
                "category": NewsCategory.HOME_IMPROVEMENT,
                "hot_topic": design_topic,
                "description": "Indian Green Building Council (IGBC) certified residential towers featuring rainwater harvesting, double-glazed windows, and rooftop solar micro-grids offer substantial utility savings and lower property taxes.",
                "excerpt": "How eco-friendly residential architecture is transforming modern living standards and delivering sustainable resale premiums.",
                "content": "Sustainable building tech significantly cuts cooling loads during coastal summers. Certified green buildings also command 8-10% higher secondary market resale valuations compared to conventional concrete builds.",
                "news_link": "https://www.thehindubusinessline.com/economy/green-buildings-and-sustainable-real-estate-trends/article67923456.ece",
                "author_name": "Pooja Mohanty",
                "author_role": "Sustainable Architecture Consultant",
                "read_time": "4 min read",
                "read_time_minutes": 4,
                "views_count": 1980,
                "likes_count": 112,
                "tags": ["GreenBuilding", "SolarEnergy", "IGBC", "EcoFriendly", "HomeImprovement"],
                "status": "published",
                "is_featured": False,
                "is_trending": False,
            },
            {
                "title": "Commercial Real Estate Boom: Grade-A Office Absorption Hits Record High in Infovalley",
                "category": NewsCategory.MARKET_TRENDS,
                "hot_topic": trends_topic,
                "description": "IT, fintech, and semiconductor firms expanding operations into Eastern India have driven Grade-A office space vacancy down to historic lows of under 4.2% across Infovalley and Janpath.",
                "excerpt": "High institutional demand and IT sector expansion fuel double-digit commercial rental growth across Bhubaneswar.",
                "content": "Global tech corporations and Tier-1 IT services have leased over 1.8 million square feet of Grade-A space in the past four quarters, creating strong demand for executive housing in nearby residential hubs.",
                "news_link": "https://www.financialexpress.com/market/commercial-real-estate-eastern-india-it-corridor-record-leasing/3421567/",
                "author_name": "CityNest Commercial Desk",
                "author_role": "Commercial Real Estate Lead",
                "read_time": "5 min read",
                "read_time_minutes": 5,
                "views_count": 2450,
                "likes_count": 135,
                "tags": ["CommercialRealty", "Infovalley", "OfficeSpace", "RentalYield", "Fintech"],
                "status": "published",
                "is_featured": False,
                "is_trending": True,
            },
            {
                "title": "Top 5 Interior Design Trends Transforming Modern Apartments in 2026",
                "category": NewsCategory.HOME_IMPROVEMENT,
                "hot_topic": design_topic,
                "description": "From biophilic indoor vertical gardens and acoustic fluted wood panelling to voice-activated ambient lighting, explore the leading interior styling trends that maximize compact living spaces.",
                "excerpt": "Expert tips on modern minimalist interior design, modular kitchen ergonomics, and smart home automation aesthetics.",
                "content": "Modern urban homeowners are opting for open-concept floorplans with concealed storage solutions, natural quartz countertops, and smart multi-scene lighting setups that adapt between work-from-home and entertaining.",
                "news_link": "https://www.architecturaldigest.in/story/modern-apartment-interior-design-trends-2026/",
                "author_name": "Tanmayee Rath",
                "author_role": "Lead Interior Stylist",
                "read_time": "4 min read",
                "read_time_minutes": 4,
                "views_count": 3890,
                "likes_count": 275,
                "tags": ["InteriorDesign", "ModularKitchen", "SmartHome", "HomeDecor", "Aesthetics"],
                "status": "published",
                "is_featured": False,
                "is_trending": False,
            },
            {
                "title": "Property Tax Reforms: BMC Launches Instant Online Assessment & QR Code Mutation",
                "category": NewsCategory.LEGAL_POLICY,
                "hot_topic": legal_topic,
                "description": "Bhubaneswar Municipal Corporation (BMC) has fully digitized holdings tax assessments with GIS-mapped property IDs, automated online mutation status, and digital receipt generation.",
                "excerpt": "Step-by-step walkthrough of BMC's new citizen portal for hassle-free property tax filing, name transfer, and annual rebate claims.",
                "content": "Citizens can now calculate their annual holding tax, download digitized mutation certificates, and verify municipal revenue clearance in under 10 minutes using the newly deployed BMC e-services portal.",
                "news_link": "https://sambadenglish.com/bmc-launches-online-gis-property-tax-and-mutation-portal/article-129482.html",
                "author_name": "CityNest Legal Desk",
                "author_role": "Municipal Affairs Analyst",
                "read_time": "3 min read",
                "read_time_minutes": 3,
                "views_count": 3340,
                "likes_count": 190,
                "tags": ["PropertyTax", "BMC", "Bhubaneswar", "DigitalGovernance", "Mutation"],
                "status": "published",
                "is_featured": False,
                "is_trending": False,
            },
        ]

        created_articles = []
        for item in articles_data:
            title = item["title"]

            def _seed_one_article():
                article = NewsArticle.objects.filter(title=title).first()
                if not article:
                    article = NewsArticle(
                        title=title,
                        category=item["category"],
                        hot_topic=item.get("hot_topic"),
                        description=item["description"],
                        excerpt=item.get("excerpt", ""),
                        content=item.get("content", ""),
                        news_link=item.get("news_link", ""),
                        author_name=item.get("author_name", "CityNest"),
                        author_role=item.get("author_role", "Editor"),
                        read_time=item.get("read_time", "4 min read"),
                        read_time_minutes=item.get("read_time_minutes", 4),
                        views_count=item.get("views_count", 100),
                        likes_count=item.get("likes_count", 10),
                        tags=item.get("tags", []),
                        status=item.get("status", "published"),
                        is_published=True,
                        is_featured=item.get("is_featured", False),
                        is_trending=item.get("is_trending", False),
                        published_at=timezone.now(),
                    )
                    article.save()
                    is_new = True
                else:
                    for k, v in item.items():
                        setattr(article, k, v)
                    article.is_published = True
                    article.save()
                    is_new = False

                return article, is_new

            article, is_new = run_with_retry(_seed_one_article)
            created_articles.append(article)
            self.stdout.write(f"  [{'Created' if is_new else 'Updated'}] Article #{article.id}: {article.title[:45]}...")

        return created_articles


