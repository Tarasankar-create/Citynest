import logging
import time
from django.conf import settings

logger = logging.getLogger(__name__)

_last_check_ts = 0.0
_cached_is_available = False


def is_redis_available(timeout: float = 0.8) -> bool:
    """
    Checks whether the configured Redis instance (local or remote/cloud) is responsive
    AND Celery task dispatch is explicitly enabled via USE_CELERY=True.
    When USE_CELERY is not True (default), returns False so callers execute tasks
    locally/via threads rather than abandoning tasks in an unconsumed Redis queue.
    """
    import os
    if os.getenv("USE_CELERY", "").lower() not in ("true", "1", "yes"):
        return False

    global _last_check_ts, _cached_is_available
    now = time.time()
    if now - _last_check_ts < 5.0:
        return _cached_is_available

    url = (
        getattr(settings, "CELERY_BROKER_URL", None)
        or getattr(settings, "REDIS_URL", None)
        or "redis://localhost:6379/0"
    )

    try:
        import redis
        r = redis.from_url(url, socket_timeout=timeout)
        _cached_is_available = bool(r.ping())
    except Exception as exc:
        logger.debug("Redis availability check failed: %s", exc)
        _cached_is_available = False

    _last_check_ts = now
    return _cached_is_available


# Alias for backward compatibility
_is_redis_available = is_redis_available
