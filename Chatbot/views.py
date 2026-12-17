from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from django.shortcuts import get_object_or_404

from .models import ChatSession, ChatMessage
from .serializers import (
    ChatMessageRequestSerializer,
    ChatbotLeadSerializer,
    ChatSessionSerializer,
    ChatFeedbackSerializer,
)
from .services.role_svc import detect_user_role, get_role_configuration
from .services.router import process_chat_message
from .services.lead_svc import handle_lead_capture


class ChatbotConfigView(APIView):
    """
    Returns initial chatbot configuration, welcome message, prompt chips,
    and initializes or returns a session_id. Tailored automatically by user role.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        session_id = request.query_params.get("session_id")
        if session_id:
            session, _ = ChatSession.objects.get_or_create(session_id=session_id)
        else:
            session = ChatSession.objects.create()

        user = request.user if request.user.is_authenticated else None
        role = detect_user_role(user=user, query_params=request.query_params)
        role_cfg = get_role_configuration(role, user=user)

        return Response({
            "status": "success",
            "session_id": session.session_id,
            "role": role,
            "greeting": role_cfg["greeting"],
            "categories": role_cfg["categories"],
            "quick_replies": role_cfg["quick_replies"],
        }, status=status.HTTP_200_OK)


class ChatbotMessageView(APIView):
    """
    Main endpoint for sending user messages to the chatbot.
    Rate-limited to 60 messages/minute.
    """
    permission_classes = [AllowAny]
    throttle_scope = "chatbot_message"

    def post(self, request):
        serializer = ChatMessageRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"status": "error", "errors": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        result = process_chat_message(
            text=data["message"],
            session_id=data.get("session_id"),
            user=request.user if request.user.is_authenticated else None,
            context=data.get("context"),
            action=data.get("action"),
            action_payload=data.get("action_payload"),
        )

        return Response({
            "status": "success",
            **result,
        }, status=status.HTTP_200_OK)


class ChatbotLeadView(APIView):
    """
    Direct lead submission / site inspection request from the chat interface.
    Rate-limited to 10 submissions/minute.
    """
    permission_classes = [AllowAny]
    throttle_scope = "chatbot_lead"

    def post(self, request):
        serializer = ChatbotLeadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"status": "error", "errors": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        session = None
        if data.get("session_id"):
            session = ChatSession.objects.filter(session_id=data["session_id"]).first()

        result = handle_lead_capture(data, session=session)
        http_status = status.HTTP_201_CREATED if result.get("success") else status.HTTP_400_BAD_REQUEST

        return Response({
            "status": "success" if result.get("success") else "error",
            **result,
        }, status=http_status)


class ChatbotHistoryView(APIView):
    """
    Retrieves previous message history for a given session.
    If the session belongs to a registered user, access is restricted to that user or admins.
    """
    permission_classes = [AllowAny]

    def get(self, request, session_id):
        session = get_object_or_404(ChatSession, session_id=session_id)

        # Enforce session privacy if claimed by a user
        if session.user is not None:
            if not request.user or not request.user.is_authenticated:
                return Response(
                    {"status": "error", "message": "Authentication required to view this session."},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            is_owner = (request.user == session.user)
            is_admin_or_staff = (
                getattr(request.user, "is_staff", False)
                or getattr(request.user, "is_admin", False)
                or getattr(request.user, "role", "") in ["ADMIN", "CITY_NEST_ADMIN"]
            )
            if not (is_owner or is_admin_or_staff):
                return Response(
                    {"status": "error", "message": "You do not have permission to view this chat history."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        serializer = ChatSessionSerializer(session)
        session_data = serializer.data

        # Support message windowing (default latest 50)
        try:
            limit = int(request.query_params.get("limit", 50))
        except (ValueError, TypeError):
            limit = 50
        limit = max(1, min(limit, 100))

        if len(session_data.get("messages", [])) > limit:
            session_data["messages"] = session_data["messages"][-limit:]

        return Response({
            "status": "success",
            "session": session_data,
        }, status=status.HTTP_200_OK)


class ChatbotFeedbackView(APIView):
    """
    Submits thumbs up / down feedback and optional notes for a bot message.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ChatFeedbackSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"status": "error", "errors": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        message = get_object_or_404(ChatMessage, id=data["message_id"])

        if message.sender != ChatMessage.SENDER_BOT:
            return Response(
                {"status": "error", "message": "Feedback can only be provided for bot messages."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        message.is_helpful = data["is_helpful"]
        if "feedback_notes" in data:
            message.feedback_notes = data["feedback_notes"]
        message.save(update_fields=["is_helpful", "feedback_notes"])

        return Response({
            "status": "success",
            "message": "Thank you for your feedback!",
            "message_id": message.id,
            "is_helpful": message.is_helpful,
        }, status=status.HTTP_200_OK)


class ChatbotSessionCloseView(APIView):
    """
    Closes or concludes an active chat session.
    """
    permission_classes = [AllowAny]

    def post(self, request, session_id):
        session = get_object_or_404(ChatSession, session_id=session_id)

        # Enforce session privacy if claimed by a user
        if session.user is not None:
            if not request.user or not request.user.is_authenticated:
                return Response(
                    {"status": "error", "message": "Authentication required to close this session."},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            is_owner = (request.user == session.user)
            is_admin = (
                getattr(request.user, "is_staff", False)
                or getattr(request.user, "is_admin", False)
                or getattr(request.user, "role", "") in ["ADMIN", "CITY_NEST_ADMIN"]
            )
            if not (is_owner or is_admin):
                return Response(
                    {"status": "error", "message": "You do not have permission to close this session."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        session.is_active = False
        session.save(update_fields=["is_active", "updated_at"])

        return Response({
            "status": "success",
            "message": "Chat session closed successfully.",
            "session_id": session.session_id,
            "is_active": session.is_active,
        }, status=status.HTTP_200_OK)
