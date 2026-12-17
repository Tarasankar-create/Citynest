from django.urls import path

from .views import (
    AdminPropertyDetailView,
    AdminPropertyListView,
    AdminPropertyModerationView,
    AdminPropertySendPaymentLinkView,
    AdminPropertyTogglePopularView,
    AdminPropertyRequestDetailView,
    AdminPropertyRequestListCreateView,
    AdminPropertyRequestCreateBannerView,
    AdminPropertyRequestMediaUploadView,
    AdminPropertyRequestSendMessageView,
    AdminPropertyRequestSendPaymentView,
    AdminPropertyRequestStatusView,
    AgentPropertyDetailView,
    AgentPropertyListView,
    AgentSaveChecklistView,
    AgentSendOwnerOTPView,
    AgentStartChecklistView,
    AgentVerifyOwnerOTPView,
    AgentRejectVerificationView,
    PropertyDetailView,
    PropertyDraftView,
    PropertyListCreateView,
    PropertyListingEligibilityView,
    PropertyMediaDeleteView,
    PropertyToggleStatusView,
    PropertyRenewView,
    PropertyResubmitView,
    PropertyReapplyApprovalView,
    PropertyPaymentPageView,
    PropertyActivatePlanView,
    PropertyVerifyPlanPaymentView,
    PropertyVerifyRenewalPaymentView,
    ListingLifecycleConfigView,
    PropertyUpdateAvailabilityStatusView,
    PropertyAvailabilityCheckRespondView,
    PropertyAvailabilityCheckEmailActionView,
    PropertyVerifyView,
    PublicPropertyDetailView,
    PublicPropertyListView,
    VerificationFeeView,
    PropertyBoostPlanListView,
    PropertyBoostInitiateView,
    PropertyBoostVerifyView,
    AdminPropertyGenerateVerificationPaymentView,
    PropertyVerificationPaymentPageView,
    PropertyInitiateVerificationPaymentView,
    PropertyVerifyVerificationPaymentView,
    PropertyRequestVerifiedTagView,
    PropertyBookInspectionSlotView,
    PropertyRescheduleInspectionSlotView,
    PropertyCancelVerificationRequestView,
    PropertyRequestPlansView,
    PropertyRequestVerifyPaymentView,
    PropertyRequestResubmitView,
    PropertyRequestCancelView,
    PropertyRequestPaymentPageView,
    PropertyRequestSelectPlanView,
    PropertyListingEditRequestView,
    PropertyListingEditRequestCancelView,
    PropertyRequestEditRequestView,
    PropertyRequestEditRequestCancelView,
    AdminEditRequestListView,
    AdminEditRequestDetailView,
    AdminEditRequestActionView,
)
from ContentManagement.views import BannerCalendarAvailabilityView
from Builder.views import (
    BuilderProjectListCreateView,
    BuilderProjectDetailView,
)
from PropertyChat.views import (
    PropertyChatMyChatsView,
    PropertyChatSendMessageView,
    PropertyChatThreadDetailView,
    PropertyChatMessageCreateView,
    PropertyChatThreadMarkReadView,
    PropertyChatUnreadCountView,
    PropertyChatThreadListView,
)

urlpatterns = [
    # =========================================================================
    # 0. "MY CHAT" FOR PROPERTY OWNER (PROPERTY-WISE)
    # =========================================================================
    path("chat/", PropertyChatMyChatsView.as_view(), name="owner-chat"),
    path("my-chat/", PropertyChatMyChatsView.as_view(), name="owner-my-chat"),
    path("my-chats/", PropertyChatMyChatsView.as_view(), name="owner-my-chats"),
    path("chat/unread-count/", PropertyChatUnreadCountView.as_view(), name="owner-chat-unread-count"),
    path("chat/threads/", PropertyChatThreadListView.as_view(), name="owner-chat-threads"),
    path("chat/threads/<str:thread_id>/", PropertyChatThreadDetailView.as_view(), name="owner-chat-thread-detail"),
    path("chat/threads/<str:thread_id>/messages/", PropertyChatMessageCreateView.as_view(), name="owner-chat-message-create"),
    path("chat/threads/<str:thread_id>/reply/", PropertyChatMessageCreateView.as_view(), name="owner-chat-reply"),
    path("chat/threads/<str:thread_id>/read/", PropertyChatThreadMarkReadView.as_view(), name="owner-chat-thread-read"),

    # =========================================================================
    # 1. SUBSCRIPTION QUOTA & AD POSTING ELIGIBILITY CHECKS
    # =========================================================================
    # GET: Check if logged-in user (Owner, Agent, Builder, Buyer) has remaining listing
    # quota in an active plan. Returns `requires_plan_selection: false` (skip plan screen)
    # or `true` (user must select an Admin plan before posting).
    path("properties/check-subscription/", PropertyListingEligibilityView.as_view(), name="property-check-subscription"),
    path("properties/eligibility/", PropertyListingEligibilityView.as_view(), name="property-eligibility"),
    path("check-subscription/", PropertyListingEligibilityView.as_view(), name="check-subscription"),
    path("eligibility/", PropertyListingEligibilityView.as_view(), name="eligibility"),

    # =========================================================================
    # 2. FIELD AGENT MOBILE APP & ON-SITE VERIFICATION CHECKLIST
    # =========================================================================
    # GET: List properties assigned to the logged-in Field Agent for physical inspection
    path("agent/properties/", AgentPropertyListView.as_view(), name="agent-property-list"),
    # GET: View complete property inspection specifications for assigned Field Agent
    path("agent/properties/<str:listing_id>/", AgentPropertyDetailView.as_view(), name="agent-property-detail"),
    # POST: Agent clicks "Start Inspection" upon arriving at the property site
    path("agent/properties/<str:listing_id>/start-checklist/", AgentStartChecklistView.as_view(), name="agent-property-start-checklist"),
    # POST: Save on-site inspection checklist answers, photos, structural remarks
    path("agent/properties/<str:listing_id>/checklist/save/", AgentSaveChecklistView.as_view(), name="agent-property-save-checklist"),
    # POST: Dispatch 6-digit verification OTP to the property owner's registered mobile
    path("agent/properties/<str:listing_id>/send-otp/", AgentSendOwnerOTPView.as_view(), name="agent-property-send-otp"),
    # POST: Agent enters OTP received from owner to confirm visit and award Verified Badge
    path("agent/properties/<str:listing_id>/verify-otp/", AgentVerifyOwnerOTPView.as_view(), name="agent-property-verify-otp"),

    # =========================================================================
    # 3. PUBLIC MARKETPLACE & SEARCH ENDPOINTS (NO AUTH REQUIRED)
    # =========================================================================
    # GET: Multi-facet search across active properties with filters (city, locality, BHK, price)
    path("properties/public/", PublicPropertyListView.as_view(), name="property-public-list"),
    # GET: View single public property details, photo gallery, agent contact, and features
    path("properties/public/<str:listing_id>/", PublicPropertyDetailView.as_view(), name="property-public-detail"),

    # =========================================================================
    # 4. MULTI-STEP DRAFT PERSISTENCE (STEPS 1 TO 5/7)
    # =========================================================================
    # GET: Fetch saved form draft | POST: Save draft progress | DELETE: Discard draft
    path("properties/draft/", PropertyDraftView.as_view(), name="property-draft"),
    path("draft/", PropertyDraftView.as_view(), name="property-draft-alias"),

    # =========================================================================
    # 5. BUILDER & AGENT MULTI-UNIT PROJECT MANAGEMENT
    # =========================================================================
    # GET: List builder projects | POST: Create new master project with inventory units
    path("projects/", BuilderProjectListCreateView.as_view(), name="listings-project-list-create"),
    # GET: View project details | PUT/PATCH: Update project | DELETE: Remove project
    path("projects/<str:project_id>/", BuilderProjectDetailView.as_view(), name="listings-project-detail"),

    # =========================================================================
    # 6. AUTHENTICATED PROPERTY LISTINGS CRUD (OWNER, AGENT, BUILDER, BUYER, ADMIN)
    # =========================================================================
    # GET: List user's properties (or all properties for Admin)
    # POST: Submit new ad (passes selectedPlanId if new user/quota full; or posts under active quota)
    path("properties/", PropertyListCreateView.as_view(), name="property-list-create"),
    # GET: View property listing | PUT/PATCH: Update specs/media | DELETE: Soft delete listing
    path("properties/<str:listing_id>/", PropertyDetailView.as_view(), name="property-detail"),
    # POST: Owner or Admin toggles listing active/paused status
    path("properties/<str:listing_id>/toggle-status/", PropertyToggleStatusView.as_view(), name="property-toggle-status"),
    # POST: Owner, Agent, Builder, or Admin marks property as sold, rented, or available
    path("properties/<str:listing_id>/availability/", PropertyUpdateAvailabilityStatusView.as_view(), name="property-update-availability"),
    path("properties/<str:listing_id>/mark-sold/", PropertyUpdateAvailabilityStatusView.as_view(), {"preset_status": "sold"}, name="property-mark-sold"),
    path("properties/<str:listing_id>/mark-rented/", PropertyUpdateAvailabilityStatusView.as_view(), {"preset_status": "rented"}, name="property-mark-rented"),
    path("properties/<str:listing_id>/mark-available/", PropertyUpdateAvailabilityStatusView.as_view(), {"preset_status": "available"}, name="property-mark-available"),
    # POST: Owner responds Yes/No to 15-day availability check-in or Temporary Hold notification
    path("properties/<str:listing_id>/availability-check-respond/", PropertyAvailabilityCheckRespondView.as_view(), name="property-availability-check-respond"),
    # GET: One-click signed Yes/No link from availability check-in or Temporary Hold emails
    path("properties/<str:listing_id>/availability-check-email-action/", PropertyAvailabilityCheckEmailActionView.as_view(), name="property-availability-check-email-action"),
    # POST: Owner or Admin renews an expiring/expired listing for 30 days
    path("properties/<str:listing_id>/renew/", PropertyRenewView.as_view(), name="property-renew"),
    # POST: Owner resubmits modified listing after admin revision request
    path("properties/<str:listing_id>/resubmit/", PropertyResubmitView.as_view(), name="property-resubmit"),
    # POST/GET: Owner submits or views proposed changes for live listing (Approach B: Zero downtime)
    path("properties/<str:listing_id>/edit-request/", PropertyListingEditRequestView.as_view(), name="property-edit-request"),
    path("properties/<str:listing_id>/edit-request/cancel/", PropertyListingEditRequestCancelView.as_view(), name="property-edit-request-cancel"),
    # POST: Owner or Builder Agent extends approval validity window
    path("properties/<str:listing_id>/extend-approval/", PropertyReapplyApprovalView.as_view(), name="property-extend-approval"),
    path("properties/<str:listing_id>/reapply-approval/", PropertyReapplyApprovalView.as_view(), name="property-reapply-approval"),
    # GET: Owner views post-approval payment page with locked selected plan (0% GST, no change plan)
    path("properties/<str:listing_id>/payment-page/", PropertyPaymentPageView.as_view(), name="property-payment-page"),
    # POST: Owner chooses plan (Free/Paid) for approved pending listing
    path("properties/<str:listing_id>/activate-plan/", PropertyActivatePlanView.as_view(), name="property-activate-plan"),
    # POST: Owner confirms Razorpay payment signature to publish approved listing
    path("properties/<str:listing_id>/verify-plan-payment/", PropertyVerifyPlanPaymentView.as_view(), name="property-verify-plan-payment"),
    path("properties/<str:listing_id>/verify-payment/", PropertyVerifyPlanPaymentView.as_view(), name="property-verify-payment"),
    # POST: Owner confirms Razorpay payment signature to extend active listing
    path("properties/<str:listing_id>/verify-renewal/", PropertyVerifyRenewalPaymentView.as_view(), name="property-verify-renewal-payment"),
    # DELETE: Remove a single uploaded image or document from the property media gallery
    path("properties/media/<int:media_id>/", PropertyMediaDeleteView.as_view(), name="property-media-delete"),
    # GET: Consolidated Owner Dashboard BFF (mapped under /api/owner/dashboard/)
    path("dashboard/", lambda request, *args, **kwargs: __import__("Analytics.views", fromlist=["OwnerDashboardAnalyticsView"]).OwnerDashboardAnalyticsView.as_view()(request, *args, **kwargs), name="owner-dashboard-alias"),

    # =========================================================================
    # 7. ADMIN PROPERTY MODERATION & PAYMENT LINK GENERATION
    # =========================================================================
    # POST: Admin direct verification toggle for a property
    path("properties/<str:listing_id>/verify/", PropertyVerifyView.as_view(), name="property-verify"),
    # GET: Admin view all properties across the system with filtering and pagination
    path("admin/properties/", AdminPropertyListView.as_view(), name="admin-property-list"),
    # GET: Moderation queue showing pending listings with admin_action_type (APPROVE_DIRECTLY vs APPROVE_AND_SEND_PAYMENT)
    path("admin/properties/pending/", AdminPropertyModerationView.as_view(), name="property-pending-list"),
    # PATCH: Admin updates moderation status (approved, rejected, flagged). Approves directly if covered by active plan!
    path("admin/properties/<str:listing_id>/status/", AdminPropertyModerationView.as_view(), name="property-moderation-status"),
    # POST: Admin approves ad content and generates flat Razorpay payment link (0% GST) for user's selected plan
    path("admin/properties/<str:listing_id>/send-payment-link/", AdminPropertySendPaymentLinkView.as_view(), name="admin-property-send-payment-link"),
    # POST: Admin toggles or sets popular badge for a property
    path("admin/properties/<str:listing_id>/toggle-popular/", AdminPropertyTogglePopularView.as_view(), name="admin-property-toggle-popular"),
    path("properties/<str:listing_id>/toggle-popular/", AdminPropertyTogglePopularView.as_view(), name="property-toggle-popular-alias"),
    # GET/PUT/PATCH/DELETE: Admin detailed control and management over a specific property listing
    path("admin/properties/<str:listing_id>/", AdminPropertyDetailView.as_view(), name="admin-property-detail"),
    # GET: View verification fee | PUT: Admin updates standard physical verification fee
    path("admin/verification-fee/", VerificationFeeView.as_view(), name="verification-fee"),
    path("verification-fee/", VerificationFeeView.as_view(), name="verification-fee-public"),
    # GET/PATCH: Admin dynamic listing lifecycle configuration
    path("admin/lifecycle-config/", ListingLifecycleConfigView.as_view(), name="admin-listing-lifecycle-config"),
    path("lifecycle-config/", ListingLifecycleConfigView.as_view(), name="listing-lifecycle-config-public"),

    # =========================================================================
    # 8. PROPERTY POST REQUESTS / PARTNER WITH US (WITH ADMIN 3-DOTS ACTIONS)
    # =========================================================================
    # GET: Admin lists post requests | POST: Authenticated user (Buyer, Owner, Agent, Builder) submits ad request with planId
    path("admin/property-requests/", AdminPropertyRequestListCreateView.as_view(), name="admin-property-request-list-create"),
    # GET: List active Admin-configured advertising packages (POST_PLAN) for property requests
    path("admin/property-requests/plans/", PropertyRequestPlansView.as_view(), name="admin-property-requests-plans"),
    # GET/PUT/PATCH/DELETE: Admin views and manages specific property request
    path("admin/property-requests/<str:request_id>/", AdminPropertyRequestDetailView.as_view(), name="admin-property-request-detail"),
    # POST: Admin sends chat message/inquiry note to the property request submitter
    path("admin/property-requests/<str:request_id>/send-message/", AdminPropertyRequestSendMessageView.as_view(), name="admin-property-request-send-message"),
    # GET: Fetch pre-calculated flat bill | POST: Issue flat Razorpay payment link to user
    path("admin/property-requests/<str:request_id>/send-payment-request/", AdminPropertyRequestSendPaymentView.as_view(), name="admin-property-request-send-payment"),
    # PATCH: Admin updates request status (approving automatically converts to live PropertyListing)
    path("admin/property-requests/<str:request_id>/status/", AdminPropertyRequestStatusView.as_view(), name="admin-property-request-status"),
    # POST: Upload photos and property brochures for the partner request
    path("admin/property-requests/<str:request_id>/media/", AdminPropertyRequestMediaUploadView.as_view(), name="admin-property-request-media"),
    # POST: Verify payment and mark request ready for Admin Banner placement
    path("admin/property-requests/<str:request_id>/verify-payment/", PropertyRequestVerifyPaymentView.as_view(), name="admin-property-requests-verify-payment"),
    # GET: Pre-fill banner data | POST: Admin publishes the ad into Add Banner section (BannerCampaign)
    path("admin/property-requests/<str:request_id>/create-banner/", AdminPropertyRequestCreateBannerView.as_view(), name="admin-property-request-create-banner"),
    # POST: Owner resubmits updated ad request after revision request
    path("admin/property-requests/<str:request_id>/resubmit/", PropertyRequestResubmitView.as_view(), name="admin-property-request-resubmit"),
    # POST: Owner self-cancels request (e.g. from waitlist or needs_revision)
    path("admin/property-requests/<str:request_id>/cancel/", PropertyRequestCancelView.as_view(), name="admin-property-request-cancel"),
    # GET: Payment page details, available POST_PLAN options and selected plan bill
    path("admin/property-requests/<str:request_id>/payment-page/", PropertyRequestPaymentPageView.as_view(), name="admin-property-request-payment-page"),
    # POST: Owner chooses plan or changes selected plan for ad
    path("admin/property-requests/<str:request_id>/select-plan/", PropertyRequestSelectPlanView.as_view(), name="admin-property-request-select-plan"),
    path("admin/property-requests/<str:request_id>/edit-request/", PropertyRequestEditRequestView.as_view(), name="admin-property-request-edit-request"),

    # Direct aliases without 'admin/' prefix for frontend convenience
    path("property-requests/", AdminPropertyRequestListCreateView.as_view(), name="property-request-list-create-alias"),
    path("property-requests/my/", AdminPropertyRequestListCreateView.as_view(), name="property-request-my-alias"),
    path("property-requests/my-requests/", AdminPropertyRequestListCreateView.as_view(), name="property-request-my-requests-alias"),
    path("property-requests/plans/", PropertyRequestPlansView.as_view(), name="property-requests-plans"),
    path("property-requests/calendar/", BannerCalendarAvailabilityView.as_view(), name="property-requests-calendar"),
    path("property-requests/calendar-availability/", BannerCalendarAvailabilityView.as_view(), name="property-requests-calendar-availability"),
    path("property-requests/<str:request_id>/", AdminPropertyRequestDetailView.as_view(), name="property-request-detail-alias"),
    path("property-requests/<str:request_id>/send-message/", AdminPropertyRequestSendMessageView.as_view(), name="property-request-send-message-alias"),
    path("property-requests/<str:request_id>/send-payment-request/", AdminPropertyRequestSendPaymentView.as_view(), name="property-request-send-payment-alias"),
    path("property-requests/<str:request_id>/status/", AdminPropertyRequestStatusView.as_view(), name="property-request-status-alias"),
    path("property-requests/<str:request_id>/media/", AdminPropertyRequestMediaUploadView.as_view(), name="property-request-media-alias"),
    path("property-requests/<str:request_id>/verify-payment/", PropertyRequestVerifyPaymentView.as_view(), name="property-requests-verify-payment"),
    path("property-requests/<str:request_id>/create-banner/", AdminPropertyRequestCreateBannerView.as_view(), name="property-request-create-banner-alias"),
    path("property-requests/<str:request_id>/resubmit/", PropertyRequestResubmitView.as_view(), name="property-request-resubmit"),
    path("property-requests/<str:request_id>/cancel/", PropertyRequestCancelView.as_view(), name="property-request-cancel"),
    path("property-requests/<str:request_id>/payment-page/", PropertyRequestPaymentPageView.as_view(), name="property-request-payment-page"),
    path("property-requests/<str:request_id>/select-plan/", PropertyRequestSelectPlanView.as_view(), name="property-request-select-plan"),
    path("property-requests/<str:request_id>/edit-request/", PropertyRequestEditRequestView.as_view(), name="property-request-edit-request"),
    path("property-requests/<str:request_id>/edit-request/cancel/", PropertyRequestEditRequestCancelView.as_view(), name="property-request-edit-request-cancel"),

    # Clean 'advertise/' and 'admin/advertise/' aliases for modern frontend routing
    path("admin/advertise/", AdminPropertyRequestListCreateView.as_view(), name="admin-advertise-list-create"),
    path("admin/advertise/plans/", PropertyRequestPlansView.as_view(), name="admin-advertise-plans"),
    path("admin/advertise/<str:request_id>/", AdminPropertyRequestDetailView.as_view(), name="admin-advertise-detail"),
    path("admin/advertise/<str:request_id>/send-message/", AdminPropertyRequestSendMessageView.as_view(), name="admin-advertise-send-message"),
    path("admin/advertise/<str:request_id>/send-payment-request/", AdminPropertyRequestSendPaymentView.as_view(), name="admin-advertise-send-payment"),
    path("admin/advertise/<str:request_id>/status/", AdminPropertyRequestStatusView.as_view(), name="admin-advertise-status"),
    path("admin/advertise/<str:request_id>/media/", AdminPropertyRequestMediaUploadView.as_view(), name="admin-advertise-media"),
    path("admin/advertise/<str:request_id>/verify-payment/", PropertyRequestVerifyPaymentView.as_view(), name="admin-advertise-verify-payment"),
    path("admin/advertise/<str:request_id>/create-banner/", AdminPropertyRequestCreateBannerView.as_view(), name="admin-advertise-create-banner"),
    path("admin/advertise/<str:request_id>/resubmit/", PropertyRequestResubmitView.as_view(), name="admin-advertise-resubmit"),
    path("admin/advertise/<str:request_id>/cancel/", PropertyRequestCancelView.as_view(), name="admin-advertise-cancel"),
    path("admin/advertise/<str:request_id>/payment-page/", PropertyRequestPaymentPageView.as_view(), name="admin-advertise-payment-page"),
    path("admin/advertise/<str:request_id>/pay/", PropertyRequestPaymentPageView.as_view(), name="admin-advertise-pay-alias"),
    path("admin/advertise/<str:request_id>/select-plan/", PropertyRequestSelectPlanView.as_view(), name="admin-advertise-select-plan"),
    path("admin/advertise/<str:request_id>/edit-request/", PropertyRequestEditRequestView.as_view(), name="admin-advertise-edit-request"),
    path("admin/advertise/<str:request_id>/edit-request/cancel/", PropertyRequestEditRequestCancelView.as_view(), name="admin-advertise-edit-request-cancel"),

    path("advertise/", AdminPropertyRequestListCreateView.as_view(), name="advertise-list-create-alias"),
    path("advertise/my/", AdminPropertyRequestListCreateView.as_view(), name="advertise-my-alias"),
    path("advertise/my-requests/", AdminPropertyRequestListCreateView.as_view(), name="advertise-my-requests-alias"),
    path("advertise/plans/", PropertyRequestPlansView.as_view(), name="advertise-plans-alias"),
    path("advertise/calendar/", BannerCalendarAvailabilityView.as_view(), name="advertise-calendar-alias"),
    path("advertise/calendar-availability/", BannerCalendarAvailabilityView.as_view(), name="advertise-calendar-availability-alias"),
    path("advertise/<str:request_id>/", AdminPropertyRequestDetailView.as_view(), name="advertise-detail-alias"),
    path("advertise/<str:request_id>/send-message/", AdminPropertyRequestSendMessageView.as_view(), name="advertise-send-message-alias"),
    path("advertise/<str:request_id>/send-payment-request/", AdminPropertyRequestSendPaymentView.as_view(), name="advertise-send-payment-alias"),
    path("advertise/<str:request_id>/status/", AdminPropertyRequestStatusView.as_view(), name="advertise-status-alias"),
    path("advertise/<str:request_id>/media/", AdminPropertyRequestMediaUploadView.as_view(), name="advertise-media-alias"),
    path("advertise/<str:request_id>/verify-payment/", PropertyRequestVerifyPaymentView.as_view(), name="advertise-verify-payment-alias"),
    path("advertise/<str:request_id>/create-banner/", AdminPropertyRequestCreateBannerView.as_view(), name="advertise-create-banner-alias"),
    path("advertise/<str:request_id>/resubmit/", PropertyRequestResubmitView.as_view(), name="advertise-resubmit-alias"),
    path("advertise/<str:request_id>/cancel/", PropertyRequestCancelView.as_view(), name="advertise-cancel-alias"),
    path("advertise/<str:request_id>/payment-page/", PropertyRequestPaymentPageView.as_view(), name="advertise-payment-page-alias"),
    path("advertise/<str:request_id>/pay/", PropertyRequestPaymentPageView.as_view(), name="advertise-pay-alias"),
    path("advertise/<str:request_id>/select-plan/", PropertyRequestSelectPlanView.as_view(), name="advertise-select-plan-alias"),
    path("advertise/<str:request_id>/edit-request/", PropertyRequestEditRequestView.as_view(), name="advertise-edit-request-alias"),
    path("advertise/<str:request_id>/edit-request/cancel/", PropertyRequestEditRequestCancelView.as_view(), name="advertise-edit-request-cancel-alias"),

    # =========================================================================
    # 9. FEATURED PROMOTION & SHOW PROPERTY ON TOP (BOOST)
    # =========================================================================
    # GET: List active boost duration packages (7, 15, 30 days) with prices
    path("boost-plans/", PropertyBoostPlanListView.as_view(), name="property-boost-plans"),
    path("properties/boost-plans/", PropertyBoostPlanListView.as_view(), name="property-boost-plans-alias"),
    # POST: Owner/Agent initiates Razorpay order to boost property and pin to top of search
    path("properties/<str:listing_id>/boost/", PropertyBoostInitiateView.as_view(), name="property-boost-initiate"),
    # POST: Verifies Razorpay payment signature and activates "⭐ Featured" badge until expiry
    path("properties/<str:listing_id>/boost/verify/", PropertyBoostVerifyView.as_view(), name="property-boost-verify"),

    # =========================================================================
    # 10. VERIFIED TAG PHYSICAL INSPECTION WORKFLOW (ADMIN PAYMENT & AGENT BOOKING)
    # =========================================================================
    # GET: Pre-fills inspection bill modal | POST: Admin generates Razorpay payment link for verification
    path("admin/properties/<str:listing_id>/generate-verification-payment/", AdminPropertyGenerateVerificationPaymentView.as_view(), name="admin-property-generate-verification-payment"),
    path("properties/<str:listing_id>/generate-verification-payment/", AdminPropertyGenerateVerificationPaymentView.as_view(), name="property-generate-verification-payment-alias"),
    # GET: Owner checkout page for verification fee with next plan preview
    path("properties/<str:listing_id>/verification-payment-page/", PropertyVerificationPaymentPageView.as_view(), name="property-verification-payment-page"),
    # POST: Owner initiates Razorpay order for verification fee
    path("properties/<str:listing_id>/initiate-verification-payment/", PropertyInitiateVerificationPaymentView.as_view(), name="property-initiate-verification-payment"),
    # POST: Confirm verification payment completed (marks verification_fee_paid=True)
    path("properties/<str:listing_id>/verify-verification-payment/", PropertyVerifyVerificationPaymentView.as_view(), name="property-verify-verification-payment"),
    # POST: Owner books inspection date/time slot (auto-assigns available field agent in city)
    path("properties/<str:listing_id>/book-inspection-slot/", PropertyBookInspectionSlotView.as_view(), name="property-book-inspection-slot"),
    # POST: Owner reschedules inspection appointment (enforces 2-hour cutoff policy)
    path("properties/<str:listing_id>/reschedule-inspection-slot/", PropertyRescheduleInspectionSlotView.as_view(), name="property-reschedule-inspection-slot"),
    # POST: Owner requests verified tag on existing listing
    path("properties/<str:listing_id>/request-verified-tag/", PropertyRequestVerifiedTagView.as_view(), name="property-request-verified-tag"),
    path("properties/<str:listing_id>/request-verification/", PropertyRequestVerifiedTagView.as_view(), name="property-request-verification-alias"),
    # POST: Owner cancels/opts out of verified tag request (transitions directly to CHOOSE_PLAN)
    path("properties/<str:listing_id>/cancel-verification-request/", PropertyCancelVerificationRequestView.as_view(), name="property-cancel-verification-request"),
    # POST: Field Agent rejects physical verification
    path("agent/properties/<str:listing_id>/reject-verification/", AgentRejectVerificationView.as_view(), name="property-agent-reject-verification"),

    # =========================================================================
    # 11. EDIT REQUESTS & SEAMLESS STAGING (APPROACH B)
    # =========================================================================
    # GET: Admin lists pending change requests | Filter by ?status= and ?target_type=
    path("admin/edit-requests/", AdminEditRequestListView.as_view(), name="admin-edit-request-list"),
    # GET: Admin views full detail and before/after diff of change request
    path("admin/edit-requests/<str:change_id>/", AdminEditRequestDetailView.as_view(), name="admin-edit-request-detail"),
    # POST: Admin acts on change request: APPROVE (merges changes), REJECT (discards changes), REQUEST_REVISION
    path("admin/edit-requests/<str:change_id>/action/", AdminEditRequestActionView.as_view(), name="admin-edit-request-action"),
]

