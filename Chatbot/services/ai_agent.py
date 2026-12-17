import os
import requests
from django.conf import settings

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent"


def query_llm_assistant(message_text, context_data=None):
    """
    Calls Gemini API if GEMINI_API_KEY is configured in settings or environment.
    Falls back safely to None if not configured or on network timeout.
    """
    api_key = getattr(settings, "GEMINI_API_KEY", None) or os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None

    system_instruction = (
        "You are 'NestBot', the friendly, professional AI real estate assistant for CityNest (citynest.in), "
        "a premier property portal operating in Bhubaneswar, Cuttack, and Odisha, India. "
        "Help users with property discovery, site visits, home loans/EMI calculations, rates & trends, and home services. "
        "Keep answers concise, helpful, polite, and formatted with markdown bullet points."
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": f"{system_instruction}\nUser context: {context_data or {}}\nUser query: {message_text}"}
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.4,
            "maxOutputTokens": 300,
        }
    }

    try:
        response = requests.post(
            f"{GEMINI_API_URL}?key={api_key}",
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=5,
        )
        if response.status_code == 200:
            res_json = response.json()
            candidates = res_json.get("candidates", [])
            if candidates:
                text_part = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                if text_part:
                    return text_part.strip()
    except Exception:
        pass

    return None
