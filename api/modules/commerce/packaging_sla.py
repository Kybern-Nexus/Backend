"""Two-stage merchant packaging SLA sweep (24h warning -> 48h breach alert)."""

from datetime import timedelta
import logging
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.v1.app.store.models.store_model import Store
from .order_models import CheckoutOrder
from . import shipments

logger = logging.getLogger(__name__)

_SLA_WARN_HOURS = 24
_SLA_BREACH_HOURS = 48
_SLA_LOOKBACK_DAYS = 14
_REDIS_TTL_SECONDS = 30 * 24 * 3600


def _claim_sla_notice(config, key: str) -> bool:
    """Idempotently claim a one-time SLA notification key in Redis."""
    redis_url = getattr(config, "REDIS_URL", None)
    raw_url = (
        redis_url.get_secret_value()
        if hasattr(redis_url, "get_secret_value")
        else redis_url
    )
    if not raw_url:
        return False
    try:
        import redis

        client = redis.Redis.from_url(
            str(raw_url), socket_connect_timeout=1, socket_timeout=1
        )
        claimed = bool(client.set(key, "1", nx=True, ex=_REDIS_TTL_SECONDS))
        client.close()
        return claimed
    except Exception as exc:
        logger.debug("Packaging SLA Redis claim skipped: %s", exc)
        return False


def sweep(session_factory, config, *, limit: int = 50) -> dict:
    """Scan paid unpacked orders and send idempotent 24h warning / 48h breach alerts."""
    now = utcnow()
    warn_cutoff = now - timedelta(hours=_SLA_WARN_HOURS)
    breach_cutoff = now - timedelta(hours=_SLA_BREACH_HOURS)
    oldest_cutoff = now - timedelta(days=_SLA_LOOKBACK_DAYS)
    warned = 0
    breached = 0

    try:
        from api.modules.notifications.mobile_push import send_expo_push
    except Exception as exc:
        logger.debug("Packaging SLA push unavailable: %s", exc)
        return {"warned": 0, "breached": 0}

    with session_factory() as db:
        orders = list(
            db.scalars(
                select(CheckoutOrder)
                .where(
                    CheckoutOrder.status == "paid",
                    CheckoutOrder.created_at <= warn_cutoff,
                    CheckoutOrder.created_at >= oldest_cutoff,
                )
                .order_by(CheckoutOrder.created_at.asc())
                .limit(limit)
            )
        )
        for order in orders:
            tracking = shipments.view(db, order)
            state = str((tracking or {}).get("state") or "preparing").lower()
            if state not in {"preparing", "paid", "awaiting_packing"}:
                continue

            store = db.get(Store, order.store_id)
            if not store or not store.owner_id:
                continue

            if order.created_at <= breach_cutoff:
                if _claim_sla_notice(config, f"martsplaza:sla:48h:{order.id}"):
                    send_expo_push(
                        db,
                        store.owner_id,
                        title=f"Urgent: Order #{order.reference} past 48h packing SLA",
                        body="Pack and dispatch immediately to prevent buyer cancellation.",
                        data={"order_id": str(order.id), "role": "seller"},
                    )
                    if order.buyer_id:
                        send_expo_push(
                            db,
                            order.buyer_id,
                            title=f"Update on Order #{order.reference}",
                            body="The store is taking longer than expected to pack your order. You can message the store or review your options in Orders.",
                            data={"order_id": str(order.id), "role": "buyer"},
                        )
                    logger.warning(
                        "commerce.packaging_sla.breached order_id=%s store_id=%s",
                        order.id,
                        order.store_id,
                    )
                    breached += 1
            else:
                if _claim_sla_notice(config, f"martsplaza:sla:24h:{order.id}"):
                    send_expo_push(
                        db,
                        store.owner_id,
                        title=f"24 hrs left to pack Order #{order.reference}",
                        body="Confirm packaging and mark items packed in Seller Hub to stay on time.",
                        data={"order_id": str(order.id), "role": "seller"},
                    )
                    warned += 1

    return {"warned": warned, "breached": breached}
