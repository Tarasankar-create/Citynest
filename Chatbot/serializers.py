from rest_framework import serializers
from .models import ChatSession, ChatMessage


import json


def validate_context_payload(value):
    """Safeguard against maliciously large or deeply nested context payloads."""
    if not isinstance(value, dict):
        raise serializers.ValidationError("Context must be a JSON dictionary.")
    if len(value) > 30:
        raise serializers.ValidationError("Context dictionary cannot have more than 30 keys.")
    try:
        encoded = json.dumps(value)
        if len(encoded) > 20480:  # 20 KB limit
            raise serializers.ValidationError("Context dictionary cannot exceed 20KB in size.")
    except (TypeError, ValueError):
        raise serializers.ValidationError("Context values must be valid JSON.")
    return value


class ChatMessageRequestSerializer(serializers.Serializer):
    """Payload for sending a user message to the chatbot."""
    message = serializers.CharField(required=True, allow_blank=False, max_length=2000)
    session_id = serializers.CharField(required=False, allow_blank=True, max_length=100)
    context = serializers.DictField(required=False, default=dict, validators=[validate_context_payload])
    action = serializers.CharField(required=False, allow_blank=True, max_length=60)
    action_payload = serializers.DictField(required=False, default=dict)


class ChatbotLeadSerializer(serializers.Serializer):
    """Direct lead submission / site visit request from chat widget."""
    name = serializers.CharField(required=True, max_length=150)
    mobile = serializers.CharField(required=True, max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    session_id = serializers.CharField(required=False, allow_blank=True, max_length=100)
    listing_id = serializers.CharField(required=False, allow_blank=True, max_length=50)
    enquiry_type = serializers.CharField(required=False, default="GENERAL")
    scheduled_datetime = serializers.DateTimeField(required=False, allow_null=True)
    message = serializers.CharField(required=False, allow_blank=True, default="")


class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatMessage
        fields = ["id", "sender", "text", "intent", "payload", "is_helpful", "feedback_notes", "created_at"]


class ChatSessionSerializer(serializers.ModelSerializer):
    messages = ChatMessageSerializer(many=True, read_only=True)

    class Meta:
        model = ChatSession
        fields = [
            "session_id",
            "visitor_name",
            "visitor_phone",
            "visitor_email",
            "context_data",
            "is_active",
            "created_at",
            "updated_at",
            "messages",
        ]


class ChatFeedbackSerializer(serializers.Serializer):
    """Payload for submitting user thumbs up / down feedback on a bot response."""
    message_id = serializers.IntegerField(required=True)
    is_helpful = serializers.BooleanField(required=True)
    feedback_notes = serializers.CharField(required=False, allow_blank=True, max_length=255, default="")
