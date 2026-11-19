"""Known adverse outcomes cannot authorize capture or bank-refund finality."""
import hashlib
import json
from types import SimpleNamespace as NS
from uuid import uuid4
import pytest
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure import payluk_settlement_guard as guard

EXPECTED = NS(environment='test', escrow_id='a' * 24, reference='mp-' + 'b' * 32)


@pytest.mark.parametrize('data,blocked', [
    ({'id': EXPECTED.escrow_id, 'status': 'REFUNDED'}, True),
    ({'id': EXPECTED.escrow_id, 'status': 'SPLIT'}, True),
    ({'reference': EXPECTED.reference, 'status': 'reversed'}, True),
    ({'escrowDetails': {'escrowId': EXPECTED.escrow_id}, 'status': 'reversed'}, True),
    ({'id': 'c' * 24, 'status': 'REFUNDED'}, False),
    ({'id': EXPECTED.escrow_id, 'status': 'ONGOING'}, False),
])
def test_exact_commercial_match(data, blocked):
    assert guard.adverse_for(data, EXPECTED) is blocked


def run(monkeypatch, data, event='escrow.refunded', *, corrupt=False):
    raw = json.dumps(data).encode()
    intake = NS(id=uuid4(), event=event)
    verification = NS(id=uuid4(), canonical_digest=hashlib.sha256(raw).hexdigest(), encrypted_canonical='sealed')
    def decrypt(envelope, aad, config):
        assert aad == f'payluk:canonical:v1:{verification.id}:{intake.id}:{verification.canonical_digest}'
        return b'changed' if corrupt else raw
    monkeypatch.setattr(guard, 'open_payload', decrypt)
    matching = data.get("id") == EXPECTED.escrow_id or data.get("reference") == EXPECTED.reference
    db = NS(scalar=lambda query: None, execute=lambda query: NS(first=lambda: None, all=lambda: [(intake, verification)] if matching else []))
    return guard.ensure_no_adverse_settlement(db, EXPECTED, config=NS(PAYLUK_MERCHANT_ID=42))


def test_contradictory_canonical_state_still_requires_review(monkeypatch):
    with pytest.raises(CaptureNeedsReview):
        run(monkeypatch, {'id': EXPECTED.escrow_id, 'status': 'ONGOING'})


def test_canonical_adverse_state_blocks_even_for_older_event(monkeypatch):
    with pytest.raises(CaptureNeedsReview):
        run(monkeypatch, {'id': EXPECTED.escrow_id, 'status': 'REFUNDED'}, event='escrow.ongoing')


def test_unrelated_store_outcome_does_not_block(monkeypatch):
    assert run(monkeypatch, {'id': 'c' * 24, 'status': 'REFUNDED'}) is None


def test_digest_tampering_fails_closed(monkeypatch):
    with pytest.raises(CaptureNeedsReview):
        run(monkeypatch, {'id': EXPECTED.escrow_id, 'status': 'REFUNDED'}, corrupt=True)


def test_review_window_saturation_fails_closed():
    db = NS(scalar=lambda query: None, execute=lambda query: NS(first=lambda: None, all=lambda: [None] * (guard.REVIEW_LIMIT + 1)))
    with pytest.raises(CaptureNeedsReview):
        guard.ensure_no_adverse_settlement(db, EXPECTED, config=NS(PAYLUK_MERCHANT_ID=42))


@pytest.mark.parametrize('event,data,adverse,escrow,reference', [
    ('escrow.refunded', {'id': EXPECTED.escrow_id, 'status': 'ONGOING'}, 1, EXPECTED.escrow_id, None),
    ('escrow.ongoing', {'id': EXPECTED.escrow_id, 'status': 'REFUNDED'}, 1, EXPECTED.escrow_id, None),
    ('payment.escrow.success', {'reference': EXPECTED.reference, 'status': 'success'}, 0, None, EXPECTED.reference),
    ('payment.escrow.reversed', {'reference': EXPECTED.reference, 'status': 'reversed', 'escrowDetails': {'escrowId': EXPECTED.escrow_id}}, 1, EXPECTED.escrow_id, EXPECTED.reference),
])
def test_projection_keeps_event_conflicts_and_canonical_adversity(event, data, adverse, escrow, reference):
    row = NS()
    guard.project_settlement(row, event, data)
    assert (row.settlement_projection_version, row.settlement_adverse, row.settlement_escrow_id, row.settlement_reference) == (1, adverse, escrow, reference)


def test_unprojected_history_blocks_capture():
    db = NS(scalar=lambda query: None, execute=lambda query: NS(first=lambda: object()))
    with pytest.raises(CaptureNeedsReview):
        guard.ensure_no_adverse_settlement(db, EXPECTED, config=NS(PAYLUK_MERCHANT_ID=42))
