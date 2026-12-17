from rest_framework.throttling import UserRateThrottle


class PropertyChatMessageRateThrottle(UserRateThrottle):
    """
    Limits messaging rate to prevent spam/flooding in PropertyChat threads.
    Allows up to 30 messages per minute per authenticated user.
    """
    scope = "property_chat_message"
    rate = "30/minute"
