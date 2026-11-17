"""A lost funding webhook must not permanently hide an existing bound attempt."""
# ruff: noqa: F401
import pytest
from sqlalchemy import select, func
from api.infrastructure.payluk_capture_models import PaylukCaptureCheckpoint as Checkpoint
from api.infrastructure.payluk_capture_workflow import discover_bound_captures, sweep_captures
from api.infrastructure.jobs.models import OutboxEvent
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.modules.commerce.payment_models import PaymentAttempt, PaymentReceipt
from api.modules.commerce.order_models import CheckoutOrder
from verification.test_payluk_capture_workflow import capture, case, scenario, prepared, buyer_cart, chat, catalog, identity, work, API, step

pytestmark = pytest.mark.integration


@pytest.mark.parametrize('capture', [False], indirect=True)
def test_missing_webhook_is_discovered_once_and_independently_verified(capture):
    factory, _, buyer, *_ = capture[0]
    assert discover_bound_captures(factory, capture[3]) == 1
    assert discover_bound_captures(factory, capture[3]) == 0
    with factory() as db:
        row = db.get(Checkpoint, capture[1])
        assert row.state == 'pending' and row.source_charge_id is None
        assert db.scalar(select(func.count()).select_from(OutboxEvent).where(
            OutboxEvent.event_type == 'payluk.capture',
            OutboxEvent.refs['attempt_id'].astext == str(capture[1]))) == 1
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
    api = API(capture)
    assert step(capture, api)['state'] == 'pending'
    assert step(capture, api)['state'] == 'verified'
    with factory() as db:
        assert db.get(PaymentAttempt, capture[1]).state == 'created'
        assert db.scalar(select(func.count()).select_from(PaymentReceipt).where(PaymentReceipt.attempt_id == capture[1])) == 0


@pytest.mark.parametrize('capture', [False], indirect=True)
def test_dispatcher_sweep_discovers_missing_checkpoint(capture):
    assert sweep_captures(capture[0][0], capture[3]) >= 1
    with capture[0][0]() as db:
        assert db.get(Checkpoint, capture[1]).state == 'pending'


@pytest.mark.parametrize('capture', [False], indirect=True)
def test_disabled_and_other_merchant_do_not_schedule(capture):
    factory = capture[0][0]
    assert discover_bound_captures(factory, capture[3].model_copy(update={'PAYLUK_STAGING_CAPTURE_ENABLED': False})) == 0
    assert discover_bound_captures(factory, capture[3].model_copy(update={'PAYLUK_MERCHANT_ID': 999})) == 0
    with factory() as db:
        assert db.get(Checkpoint, capture[1]) is None


def test_review_checkpoint_is_not_reopened(capture):
    with capture[0][0].begin() as db:
        row = db.get(Checkpoint, capture[1])
        row.state, row.reason = 'review', 'canonical_mismatch'
    assert discover_bound_captures(capture[0][0], capture[3]) == 0
    with capture[0][0]() as db:
        assert db.get(Checkpoint, capture[1]).reason == 'canonical_mismatch'


@pytest.mark.parametrize('capture', [False], indirect=True)
def test_invalid_old_binding_gets_review_not_repeated_discovery(capture):
    with capture[0][0].begin() as db:
        db.get(PaylukOrderBinding, capture[1]).encrypted_context = 'invalid-fixture-envelope'
    assert discover_bound_captures(capture[0][0], capture[3]) == 1
    assert discover_bound_captures(capture[0][0], capture[3]) == 0
    with capture[0][0]() as db:
        assert db.get(Checkpoint, capture[1]).reason == 'binding_unavailable'


def test_valid_unpaid_escrow_does_not_consume_failure_retries(capture):
    from api.infrastructure.payluk_api import CanonicalRecord
    class Pending(API):
        async def escrow(self, *args, **kwargs):
            return CanonicalRecord(capture[2].data)
    api = Pending(capture)
    for _ in range(capture[3].PAYLUK_VERIFICATION_MAX_ATTEMPTS + 1):
        assert step(capture, api)['state'] == 'pending'
    with capture[0][0]() as db:
        row = db.get(Checkpoint, capture[1])
        assert row.attempts == 0 and row.reason == 'awaiting_funding'
        assert (row.next_at-row.updated_at).total_seconds() == capture[3].PAYLUK_CAPTURE_PENDING_INTERVAL_SECONDS


def test_unpaid_polling_has_bounded_lifetime(capture):
    from datetime import timedelta
    from api.infrastructure.payluk_api import CanonicalRecord
    class Pending(API):
        async def escrow(self, *args, **kwargs):
            return CanonicalRecord(capture[2].data)
    with capture[0][0]() as db:
        now = db.get(Checkpoint, capture[1]).created_at + timedelta(seconds=capture[3].PAYLUK_CAPTURE_PENDING_WINDOW_SECONDS)
    assert step(capture, Pending(capture), now=now)['state'] == 'review'
    with capture[0][0]() as db:
        assert db.get(Checkpoint, capture[1]).reason == 'pending_window_elapsed'
