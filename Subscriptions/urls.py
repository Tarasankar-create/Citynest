from django.urls import path
from Payments.views import AdminGSTConfigView
from .views import (
    PlanListCreateView,
    PlanDetailView,
    PlanToggleStatusView,
    AvailableSubscriptionPlansView,
    UserSelectPlanView,
    MySubscriptionView,
    InitiateSubscribeView,
    VerifyPaymentSubscribeView,
    SubscriptionHistoryView,
    AdminSubscriberListView,
    CancelSubscriptionView,
    ToggleAutoRenewView,
    PlanTypesMetadataView,
    AdminAssignPlanToUserView,
)

urlpatterns = [
    # Metadata & Types
    path("plan-types/", PlanTypesMetadataView.as_view(), name="plan-types"),

    # Plans
    path("plans/", PlanListCreateView.as_view(), name="plan-list-create"),
    path("plans/<int:pk>/", PlanDetailView.as_view(), name="plan-detail"),
    path("plans/<int:pk>/toggle-status/", PlanToggleStatusView.as_view(), name="plan-toggle-status"),
    path("plans/<int:pk>/toggle/", PlanToggleStatusView.as_view(), name="plan-toggle"),
    path("plans/<int:pk>/status/", PlanToggleStatusView.as_view(), name="plan-status-toggle"),
    path("plans/available/", AvailableSubscriptionPlansView.as_view(), name="plans-available"),
    path("available-plans/", AvailableSubscriptionPlansView.as_view(), name="plans-available-alt"),
    path("select-plan/", UserSelectPlanView.as_view(), name="user-select-plan"),
    path("select/", UserSelectPlanView.as_view(), name="user-select-plan-alt"),
    path("plans/select/", UserSelectPlanView.as_view(), name="user-select-plan-plans-alt"),
    path("my/select-plan/", UserSelectPlanView.as_view(), name="user-my-select-plan"),

    # User Subscription
    path("my/", MySubscriptionView.as_view(), name="my-subscription"),
    path("my-subscription/", MySubscriptionView.as_view(), name="my-subscription-alt"),
    path("current/", MySubscriptionView.as_view(), name="subscription-current"),
    path("active/", MySubscriptionView.as_view(), name="subscription-active"),
    path("subscribe/", InitiateSubscribeView.as_view(), name="subscribe-initiate"),
    path("plans/initiate/", InitiateSubscribeView.as_view(), name="subscribe-initiate-plans-alt"),
    path("verify-payment/", VerifyPaymentSubscribeView.as_view(), name="subscribe-verify"),
    path("verify/", VerifyPaymentSubscribeView.as_view(), name="subscribe-verify-alt1"),
    path("subscribe/verify/", VerifyPaymentSubscribeView.as_view(), name="subscribe-verify-alt2"),
    path("plans/verify-payment/", VerifyPaymentSubscribeView.as_view(), name="subscribe-verify-plans-alt"),
    path("history/", SubscriptionHistoryView.as_view(), name="subscription-history"),
    path("cancel/", CancelSubscriptionView.as_view(), name="subscription-cancel"),
    path("my/cancel/", CancelSubscriptionView.as_view(), name="subscription-my-cancel"),
    path("toggle-auto-renew/", ToggleAutoRenewView.as_view(), name="subscription-toggle-auto-renew"),
    path("my/auto-renew/", ToggleAutoRenewView.as_view(), name="subscription-my-auto-renew"),

    # Admin views
    path("gst-config/", AdminGSTConfigView.as_view(), name="subscription-gst-config"),
    path("admin/gst-config/", AdminGSTConfigView.as_view(), name="subscription-admin-gst-config"),
    path("admin/subscribers/", AdminSubscriberListView.as_view(), name="admin-subscribers"),
    path("admin/assign-plan/", AdminAssignPlanToUserView.as_view(), name="admin-assign-plan"),
    path("admin/assign/", AdminAssignPlanToUserView.as_view(), name="admin-assign-plan-alt"),
]
