import logging
import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def post_webhook(payload: dict) -> dict:
    endpoints = getattr(settings, 'NOTIFICATION_WEBHOOK_ENDPOINTS', [])
    timeout = getattr(settings, 'NOTIFICATION_WEBHOOK_TIMEOUT_SECONDS', 5)

    if not endpoints:
        logger.debug("No webhook endpoints configured — skipping webhook delivery.")
        return {}

    results = {}
    for url in endpoints:
        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            results[url] = {"status_code": resp.status_code, "ok": resp.ok}
            logger.info(
                "Webhook delivered to %s — status %s", url, resp.status_code
            )
        except requests.RequestException as exc:
            results[url] = {"error": str(exc), "ok": False}
            logger.warning("Webhook delivery failed for %s: %s", url, exc)

    return results
