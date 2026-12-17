import logging
from rest_framework import status
from rest_framework.response import Response

from .permissions import IsServiceProvider
from Listings.views import (
    AdminPropertyRequestListCreateView,
    PropertyRequestPlansView,
    AdminPropertyRequestDetailView,
    PropertyRequestPaymentPageView,
    PropertyRequestSelectPlanView,
    PropertyRequestVerifyPaymentView,
    PropertyRequestResubmitView,
    PropertyRequestCancelView,
    PropertyRequestEditRequestView,
    PropertyRequestEditRequestCancelView,
    AdminPropertyRequestMediaUploadView,
)

logger = logging.getLogger(__name__)


class ServiceProviderAdvertiseListCreateView(AdminPropertyRequestListCreateView):
    """
    GET  /api/service-providers/advertise/ — List all promotional ad requests for this Service Provider.
    POST /api/service-providers/advertise/ — Submit a new promotional ad request (supports serviceListingId or standalone firm branding).
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertisePlansView(PropertyRequestPlansView):
    """
    GET /api/service-providers/advertise/plans/ — List active advertising packages for Service Providers.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseDetailView(AdminPropertyRequestDetailView):
    """
    GET   /api/service-providers/advertise/<request_id>/ — View ad details and history.
    PATCH /api/service-providers/advertise/<request_id>/ — Edit ad fields before approval.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertisePaymentPageView(PropertyRequestPaymentPageView):
    """
    GET /api/service-providers/advertise/<request_id>/payment-page/ — Retrieve payment summary, capacity, and SERVICE_PROVIDER plans.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseSelectPlanView(PropertyRequestSelectPlanView):
    """
    POST /api/service-providers/advertise/<request_id>/select-plan/ — Select package or activate via active subscription quota.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseVerifyPaymentView(PropertyRequestVerifyPaymentView):
    """
    POST /api/service-providers/advertise/<request_id>/verify-payment/ — Verify Razorpay payment and auto-schedule banner.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseResubmitView(PropertyRequestResubmitView):
    """
    POST /api/service-providers/advertise/<request_id>/resubmit/ — Resubmit revised ad request back to moderation queue.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseCancelView(PropertyRequestCancelView):
    """
    POST /api/service-providers/advertise/<request_id>/cancel/ — Self-cancel waitlisted, revised, or running ad request.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseEditRequestView(PropertyRequestEditRequestView):
    """
    GET  /api/service-providers/advertise/<request_id>/edit-request/
    POST /api/service-providers/advertise/<request_id>/edit-request/
    Zero-downtime post-approval staging edit requests for Service Provider advertisements.
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseEditRequestCancelView(PropertyRequestEditRequestCancelView):
    """
    POST /api/service-providers/advertise/<request_id>/edit-request/cancel/
    Self-cancel / withdraw a pending staging edit request (restoring the 1-lifetime edit quota).
    """
    permission_classes = [IsServiceProvider]


class ServiceProviderAdvertiseMediaUploadView(AdminPropertyRequestMediaUploadView):
    """
    POST /api/service-providers/advertise/<request_id>/media/
    Upload promotional banner images, brochures, and creative assets for an advertisement.
    """
    permission_classes = [IsServiceProvider]
