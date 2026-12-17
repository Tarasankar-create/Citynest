from django.test import TestCase
from rest_framework.test import APITestCase
from rest_framework import status

from LoginAccess.models import Admin, UserRoles, InAppNotification, NotificationType
from Listings.models import PropertyListing
from Enquiry.models import Enquiry, InstantCallback
from PropertyChat.models import PropertyChatThread, PropertyChatMessage
from PropertyChat.services import initiate_or_send_chat_message, reply_to_thread


class NotificationAndChatFixTests(APITestCase):
    def setUp(self):
        # Create Owner
        self.owner = Admin.objects.create_user(
            name="Mr. Rajesh Owner",
            mobile_number="9811111111",
            email="owner@citynest.test",
            role=UserRoles.OWNER,
            is_active=True,
            is_verified=True,
        )
        # Create Buyer
        self.buyer = Admin.objects.create_user(
            name="Ms. Priya Buyer",
            mobile_number="9822222222",
            email="buyer@citynest.test",
            role=UserRoles.BUYER,
            is_active=True,
            is_verified=True,
        )
        # Create Property Listing
        self.listing = PropertyListing.objects.create(
            user=self.owner.user_id,
            listing_title="3BHK Luxury Flat in Patia",
            property_type="Apartment",
            listing_type="Sell",
            property_price=6500000,
            city="Bhubaneswar",
            locality="Patia",
            is_active=True,
            moderation_status="approved",
        )

    def test_call_request_does_not_create_chat_message_and_notifies_owner_as_call(self):
        """
        Submitting a CALL enquiry:
        1. Must not bridge into PropertyChat.
        2. Must deliver a notification titled 'New Call Request on Your Property'.
        3. Must deliver a 'Call Request Sent' confirmation notification to the buyer.
        """
        self.client.force_authenticate(user=self.buyer)
        payload = {
            "listing_id": self.listing.listing_id,
            "name": self.buyer.name,
            "mobile": self.buyer.mobile_number,
            "enquiry_type": "CALL",
            "contact_type": "call",
            "message": "Please call me regarding payment plans.",
        }
        res = self.client.post("/api/enquiry/enquiries/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("Call request submitted", res.data["message"])
        self.assertIsNone(res.data.get("chat_thread"))

        # Verify no PropertyChat message was created
        self.assertFalse(PropertyChatMessage.objects.filter(thread__property_id=self.listing.listing_id).exists())

        # Verify Owner received call request notification
        owner_notif = InAppNotification.objects.filter(recipient=self.owner, title__icontains="Call Request").first()
        self.assertIsNotNone(owner_notif)
        self.assertIn("requested a phone callback", owner_notif.message)
        self.assertIn("/owner/leads", owner_notif.action_url)

        # Verify Buyer received confirmation notification
        buyer_notif = InAppNotification.objects.filter(recipient=self.buyer, title__icontains="Call Request").first()
        self.assertIsNotNone(buyer_notif)
        self.assertIn("sent to the owner", buyer_notif.message)

    def test_chat_message_uses_chat_notification_type_and_role_action_url(self):
        """
        Sending a chat message generates notification_type='chat' and role-specific tab.
        """
        # Buyer initiates chat
        th, msg, _ = initiate_or_send_chat_message(
            buyer=self.buyer,
            property_id=self.listing.listing_id,
            custom_message="Hello, is this flat still available?",
        )
        owner_notif = InAppNotification.objects.filter(recipient=self.owner, title__icontains="New Chat Inquiry").first()
        self.assertIsNotNone(owner_notif)
        self.assertEqual(owner_notif.notification_type, "chat")
        self.assertIn("tab=selling", owner_notif.action_url)

        # Owner replies to buyer
        reply_to_thread(
            thread=th,
            sender=self.owner,
            text="Yes, it is available for visit tomorrow.",
        )
        buyer_notif = InAppNotification.objects.filter(recipient=self.buyer, title__icontains="New message from").first()
        self.assertIsNotNone(buyer_notif)
        self.assertEqual(buyer_notif.notification_type, "chat")
        self.assertIn("tab=buying", buyer_notif.action_url)

    def test_unauthenticated_notifications_does_not_leak_admin_notifications(self):
        """
        Unauthenticated GET /api/notifications/ must not return admin notifications.
        """
        admin = Admin.objects.create_user(
            name="Super Admin",
            mobile_number="9990000000",
            email="admin@citynest.test",
            role=UserRoles.ADMIN,
            is_active=True,
        )
        InAppNotification.objects.create(
            recipient=admin,
            title="Secret Admin Lead Alert",
            message="Confidential system notification",
            notification_type=NotificationType.LEAD,
        )

        # Unauthenticated request without token or user_id
        res = self.client.get("/api/notifications/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["unread_count"], 0)
        self.assertEqual(len(res.data["results"]), 0)

    def test_instant_callback_notifies_owner_and_buyer(self):
        """
        Submitting an InstantCallback for a listing notifies both owner and registered buyer.
        """
        payload = {
            "name": self.buyer.name,
            "mobile": self.buyer.mobile_number,
            "preferred_time": "Evening (4PM-8PM)",
            "listing_id": self.listing.listing_id,
        }
        res = self.client.post("/api/enquiry/callbacks/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Owner notified
        owner_cb_notif = InAppNotification.objects.filter(recipient=self.owner, title__icontains="Callback").first()
        self.assertIsNotNone(owner_cb_notif)
        self.assertIn("Evening", owner_cb_notif.message)

        # Buyer confirmed
        buyer_cb_notif = InAppNotification.objects.filter(recipient=self.buyer, title__icontains="Callback").first()
        self.assertIsNotNone(buyer_cb_notif)
        self.assertIn("received", buyer_cb_notif.message)
