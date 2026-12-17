import logging
from celery import shared_task
from .services import generate_daily_analytics_snapshot

logger = logging.getLogger(__name__)


@shared_task(name="analytics.generate_daily_snapshot_task")
def generate_daily_snapshot_task(target_date_str: str = None):
    """Periodic Celery beat task to generate platform daily analytics snapshot."""
    try:
        from datetime import datetime
        target_date = datetime.strptime(target_date_str, "%Y-%m-%d").date() if target_date_str else None
        snapshot = generate_daily_analytics_snapshot(target_date=target_date)
        logger.info("Daily analytics snapshot task completed for date: %s", snapshot.date)
        return str(snapshot.date)
    except Exception as exc:
        logger.exception("Failed to generate daily analytics snapshot: %s", exc)
        return None



@shared_task(name="analytics.sync_single_city_task")
def task_sync_single_city(city_name: str):
    """Background async worker to sync a single city out-of-band."""
    try:
        from .reef_insights_svc import sync_city_market_insight
        insight, govt = sync_city_market_insight(city_name)
        logger.info("Successfully synced market insights for city %s", city_name)
        return {"city": city_name, "median_rate": float(insight.median_asking_price_per_sqft)}
    except Exception as exc:
        logger.exception("Failed to sync market insights for city %s: %s", city_name, exc)
        return None


@shared_task(name="analytics.sync_all_market_insights_task")
def task_sync_all_market_insights():
    """Weekly Celery Beat task to refresh price insights across all major cities."""
    from .reef_insights_svc import sync_city_market_insight, ODISHA_CITY_DEFAULTS
    results = {}
    for city in ODISHA_CITY_DEFAULTS.keys():
        try:
            insight, _ = sync_city_market_insight(city)
            results[city] = float(insight.median_asking_price_per_sqft)
        except Exception as e:
            logger.error("Periodic sync failed for %s: %s", city, str(e))
    logger.info("Weekly market insights sync completed: %s", results)
    return results
