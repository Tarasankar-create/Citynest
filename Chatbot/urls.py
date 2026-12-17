from django.urls import path
from .views import (
    ChatbotConfigView,
    ChatbotMessageView,
    ChatbotLeadView,
    ChatbotHistoryView,
    ChatbotFeedbackView,
    ChatbotSessionCloseView,
)

urlpatterns = [
    path("config/", ChatbotConfigView.as_view(), name="chatbot-config"),
    path("message/", ChatbotMessageView.as_view(), name="chatbot-message"),
    path("lead/", ChatbotLeadView.as_view(), name="chatbot-lead"),
    path("history/<str:session_id>/", ChatbotHistoryView.as_view(), name="chatbot-history"),
    path("feedback/", ChatbotFeedbackView.as_view(), name="chatbot-feedback"),
    path("session/<str:session_id>/close/", ChatbotSessionCloseView.as_view(), name="chatbot-session-close"),
]
