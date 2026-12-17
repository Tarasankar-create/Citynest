from rest_framework import serializers
from .models import PropertyChatThread, PropertyChatMessage


class PropertyChatMessageSerializer(serializers.ModelSerializer):
    sender_id = serializers.IntegerField(source="sender.id", read_only=True)
    sender_name = serializers.SerializerMethodField()
    is_me = serializers.SerializerMethodField()
    formatted_time = serializers.SerializerMethodField()

    class Meta:
        model = PropertyChatMessage
        fields = [
            "id",
            "sender_id",
            "sender_name",
            "sender_role",
            "is_me",
            "text",
            "attachment_url",
            "is_system_generated",
            "is_read",
            "read_at",
            "created_at",
            "formatted_time",
        ]

    def get_sender_name(self, obj):
        return getattr(obj.sender, "name", None) or obj.sender_role.replace("_", " ").title()

    def get_is_me(self, obj):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            return obj.sender_id == request.user.id
        return False

    def get_formatted_time(self, obj):
        if obj.created_at:
            return obj.created_at.strftime("%I:%M %p")
        return ""


class PropertyChatThreadDetailSerializer(serializers.ModelSerializer):
    messages = serializers.SerializerMethodField()
    property = serializers.SerializerMethodField()
    counterpart = serializers.SerializerMethodField()
    unread_count = serializers.SerializerMethodField()
    total_messages_count = serializers.SerializerMethodField()
    has_more_messages = serializers.SerializerMethodField()
    oldest_message_id = serializers.SerializerMethodField()
    quick_replies = serializers.SerializerMethodField()
    is_cleared = serializers.SerializerMethodField()

    class Meta:
        model = PropertyChatThread
        fields = [
            "thread_id",
            "property_id",
            "property_type",
            "status",
            "buyer_contact_shared",
            "seller_contact_shared",
            "property",
            "counterpart",
            "unread_count",
            "total_messages_count",
            "has_more_messages",
            "oldest_message_id",
            "is_cleared",
            "quick_replies",
            "created_at",
            "updated_at",
            "messages",
        ]

    def get_property(self, obj):
        prop_meta = {}
        try:
            from .services import resolve_property_and_seller
            prop_meta = resolve_property_and_seller(obj.property_id)
        except Exception:
            pass

        return {
            "property_id": obj.property_id,
            "property_type": obj.property_type,
            "title": obj.property_title or f"Property #{obj.property_id}",
            "price": obj.property_price,
            "image": obj.property_image,
            "city": obj.property_city,
            "locality": obj.property_locality,
            "is_closed": not prop_meta.get("is_available", True),
            "availability_status": prop_meta.get("availability_status", "AVAILABLE"),
            "closed_reason": prop_meta.get("closed_reason", ""),
        }

    def get_counterpart(self, obj):
        request = self.context.get("request")
        current_user = request.user if request and request.user.is_authenticated else None
        from .services import mask_phone_number, mask_email_address, get_user_presence

        if current_user and current_user.pk == obj.buyer_id:
            # Current user is Buyer, counterpart is Seller
            # Check if seller contact is shared or listing opted into public sharing
            seller_phone_raw = obj.seller_phone or getattr(obj.seller, "mobile_number", "")
            seller_email_raw = getattr(obj.seller, "email", "")
            is_unmasked = bool(obj.seller_contact_shared)

            display_phone = seller_phone_raw if is_unmasked else mask_phone_number(seller_phone_raw)
            display_email = seller_email_raw if is_unmasked else mask_email_address(seller_email_raw)

            return {
                "id": obj.seller.pk,
                "user_id": getattr(obj.seller, "user_id", ""),
                "name": obj.seller_name or getattr(obj.seller, "name", "Seller"),
                "role": obj.seller_role,
                "role_label": obj.seller_role.replace("_", " ").title(),
                "phone": display_phone,
                "email": display_email,
                "is_contact_masked": not is_unmasked,
                "can_share_contact": not bool(obj.buyer_contact_shared),
                "presence": get_user_presence(obj.seller),
            }
        else:
            # Current user is Seller, counterpart is Buyer
            buyer_phone_raw = obj.buyer_phone or getattr(obj.buyer, "mobile_number", "")
            buyer_email_raw = obj.buyer_email or getattr(obj.buyer, "email", "")
            is_unmasked = bool(obj.buyer_contact_shared)

            display_phone = buyer_phone_raw if is_unmasked else mask_phone_number(buyer_phone_raw)
            display_email = buyer_email_raw if is_unmasked else mask_email_address(buyer_email_raw)

            return {
                "id": obj.buyer.pk,
                "user_id": getattr(obj.buyer, "user_id", ""),
                "name": obj.buyer_name or getattr(obj.buyer, "name", "Buyer"),
                "role": "BUYER",
                "role_label": "Buyer",
                "phone": display_phone,
                "email": display_email,
                "is_contact_masked": not is_unmasked,
                "can_share_contact": not bool(obj.seller_contact_shared),
                "presence": get_user_presence(obj.buyer),
            }

    def get_unread_count(self, obj):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            user = request.user
            qs = obj.chat_messages.filter(is_read=False).exclude(sender=user)
            if user.pk == obj.buyer_id and obj.buyer_cleared_at:
                qs = qs.filter(created_at__gt=obj.buyer_cleared_at)
            elif user.pk != obj.buyer_id and obj.seller_cleared_at:
                qs = qs.filter(created_at__gt=obj.seller_cleared_at)
            return qs.count()
        return 0

    def get_total_messages_count(self, obj):
        request = self.context.get("request")
        user = request.user if request and request.user and request.user.is_authenticated else None
        qs = obj.chat_messages.all()
        if user:
            if user.pk == obj.buyer_id and obj.buyer_cleared_at:
                qs = qs.filter(created_at__gt=obj.buyer_cleared_at)
            elif user.pk != obj.buyer_id and obj.seller_cleared_at:
                qs = qs.filter(created_at__gt=obj.seller_cleared_at)
        return qs.count()

    def _get_paginated_messages_qs(self, obj):
        request = self.context.get("request")
        user = request.user if request and request.user and request.user.is_authenticated else None
        limit = 50
        before_id = None
        if request:
            try:
                limit = min(max(int(request.query_params.get("limit", 50)), 1), 100)
            except (ValueError, TypeError):
                limit = 50
            before_id = request.query_params.get("before_id")

        qs = obj.chat_messages.all()

        # Respect user's cleared_at timestamp (hide messages before clear)
        if user:
            if user.pk == obj.buyer_id and obj.buyer_cleared_at:
                qs = qs.filter(created_at__gt=obj.buyer_cleared_at)
            elif user.pk != obj.buyer_id and obj.seller_cleared_at:
                qs = qs.filter(created_at__gt=obj.seller_cleared_at)

        if before_id:
            try:
                qs = qs.filter(id__lt=int(before_id))
            except (ValueError, TypeError):
                pass

        # Fetch recent `limit` messages in batch
        msgs = list(qs.order_by("-created_at")[:limit])
        msgs.reverse()  # Chronological order
        return msgs, before_id, limit

    def get_has_more_messages(self, obj):
        msgs, before_id, limit = self._get_paginated_messages_qs(obj)
        if msgs:
            oldest_id = msgs[0].id
            request = self.context.get("request")
            user = request.user if request and request.user and request.user.is_authenticated else None
            qs = obj.chat_messages.filter(id__lt=oldest_id)
            if user:
                if user.pk == obj.buyer_id and obj.buyer_cleared_at:
                    qs = qs.filter(created_at__gt=obj.buyer_cleared_at)
                elif user.pk != obj.buyer_id and obj.seller_cleared_at:
                    qs = qs.filter(created_at__gt=obj.seller_cleared_at)
            return qs.exists()
        return False

    def get_oldest_message_id(self, obj):
        msgs, _, _ = self._get_paginated_messages_qs(obj)
        if msgs:
            return msgs[0].id
        return None

    def get_quick_replies(self, obj):
        request = self.context.get("request")
        user = request.user if request and request.user and request.user.is_authenticated else None
        from .services import get_quick_replies
        return get_quick_replies(user=user, thread=obj)

    def get_is_cleared(self, obj):
        request = self.context.get("request")
        user = request.user if request and request.user and request.user.is_authenticated else None
        if user:
            if user.pk == obj.buyer_id:
                return bool(obj.buyer_cleared_at)
            return bool(obj.seller_cleared_at)
        return False

    def get_messages(self, obj):
        msgs, _, _ = self._get_paginated_messages_qs(obj)
        return PropertyChatMessageSerializer(msgs, many=True, context=self.context).data


class PropertyChatSendMessagePayloadSerializer(serializers.Serializer):
    """
    Validates buyer 'Send Message' payload supporting camelCase and snake_case aliases.
    """
    property_id = serializers.CharField(required=False, allow_blank=True)
    propertyId = serializers.CharField(required=False, allow_blank=True)
    listing_id = serializers.CharField(required=False, allow_blank=True)
    listingId = serializers.CharField(required=False, allow_blank=True)
    project_id = serializers.CharField(required=False, allow_blank=True)
    projectId = serializers.CharField(required=False, allow_blank=True)

    message = serializers.CharField(required=False, allow_blank=True, default="")
    custom_message = serializers.CharField(required=False, allow_blank=True, default="")
    attachment_url = serializers.CharField(required=False, allow_blank=True, default="")
    attachmentUrl = serializers.CharField(required=False, allow_blank=True, default="")

    # Optional contact fields for guest / unauthenticated requests
    name = serializers.CharField(required=False, allow_blank=True, default="")
    fullName = serializers.CharField(required=False, allow_blank=True, default="")
    buyerName = serializers.CharField(required=False, allow_blank=True, default="")
    mobile = serializers.CharField(required=False, allow_blank=True, default="")
    phone = serializers.CharField(required=False, allow_blank=True, default="")
    phoneNumber = serializers.CharField(required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        prop_id = (
            attrs.get("property_id")
            or attrs.get("propertyId")
            or attrs.get("listing_id")
            or attrs.get("listingId")
            or attrs.get("project_id")
            or attrs.get("projectId")
        )
        if not prop_id:
            raise serializers.ValidationError({"property_id": "A property or project ID is required."})

        attrs["resolved_property_id"] = str(prop_id).strip()
        attrs["resolved_message"] = (attrs.get("message") or attrs.get("custom_message") or "").strip()
        attrs["resolved_attachment"] = (attrs.get("attachment_url") or attrs.get("attachmentUrl") or "").strip()
        attrs["resolved_name"] = (attrs.get("name") or attrs.get("fullName") or attrs.get("buyerName") or "").strip()
        attrs["resolved_mobile"] = (attrs.get("mobile") or attrs.get("phone") or attrs.get("phoneNumber") or "").strip()
        attrs["resolved_email"] = (attrs.get("email") or "").strip()
        return attrs


class PropertyChatReplyPayloadSerializer(serializers.Serializer):
    message = serializers.CharField(required=False, allow_blank=True, default="")
    text = serializers.CharField(required=False, allow_blank=True, default="")
    attachment_url = serializers.CharField(required=False, allow_blank=True, default="")
    attachmentUrl = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        msg = (attrs.get("message") or attrs.get("text") or "").strip()
        att = (attrs.get("attachment_url") or attrs.get("attachmentUrl") or "").strip()
        if not msg and not att:
            raise serializers.ValidationError({"message": "Message text or attachment is required."})

        attrs["resolved_text"] = msg
        attrs["resolved_attachment"] = att
        return attrs
