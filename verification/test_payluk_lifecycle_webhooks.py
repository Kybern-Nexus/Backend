"""Verification tests for Item 3.5: Payout & Escrow lifecycle webhook dispatch."""

import api.v1.database.registry  # noqa: F401
from unittest.mock import MagicMock, patch
from uuid import uuid4

from api.infrastructure.payluk_reconciliation import dispatch_verified_lifecycle


def test_withdrawal_webhook_enqueues_payout_recover():
    payout_id = uuid4()
    mock_db = MagicMock()
    mock_db.scalar.return_value = MagicMock(
        id=payout_id, state="unknown", restored_at=None
    )

    with patch("api.infrastructure.payluk_reconciliation.jobs.enqueue") as enqueue_mock:
        dispatch_verified_lifecycle(
            mock_db,
            "payment.withdrawal.success",
            {"id": "w" * 24, "reference": "mpo-12345"},
        )

    enqueue_mock.assert_called_once_with(
        mock_db, "commerce.payout.recover", {"payout_id": payout_id}
    )


def test_escrow_completed_webhook_enqueues_release_recover():
    attempt_id = uuid4()
    order_id = uuid4()
    intent_id = uuid4()
    mock_db = MagicMock()
    mock_db.scalar.return_value = MagicMock(attempt_id=attempt_id)
    mock_db.get.return_value = MagicMock(id=attempt_id, order_id=order_id)
    mock_db.scalars.return_value.all.return_value = [MagicMock(id=intent_id)]

    with patch("api.infrastructure.payluk_reconciliation.jobs.enqueue") as enqueue_mock:
        dispatch_verified_lifecycle(
            mock_db,
            "escrow.completed",
            {"id": "e" * 24, "paymentToken": "PY_12345"},
        )

    enqueue_mock.assert_called_once_with(
        mock_db, "commerce.release.recover", {"intent_id": intent_id}
    )


def test_escrow_split_webhook_enqueues_wallet_refund():
    attempt_id = uuid4()
    order_id = uuid4()
    refund_id = uuid4()
    mock_db = MagicMock()
    mock_db.scalar.return_value = MagicMock(attempt_id=attempt_id)
    mock_db.get.return_value = MagicMock(id=attempt_id, order_id=order_id)
    mock_db.scalars.return_value.all.return_value = [MagicMock(id=refund_id)]

    with patch("api.infrastructure.payluk_reconciliation.jobs.enqueue") as enqueue_mock:
        dispatch_verified_lifecycle(
            mock_db,
            "escrow.split",
            {"id": "e" * 24, "paymentToken": "PY_12345"},
        )

    enqueue_mock.assert_called_once_with(
        mock_db, "buyer_wallet.refund", {"refund_id": refund_id}
    )


if __name__ == "__main__":
    test_withdrawal_webhook_enqueues_payout_recover()
    test_escrow_completed_webhook_enqueues_release_recover()
    test_escrow_split_webhook_enqueues_wallet_refund()
    print("ALL 3 LIFECYCLE WEBHOOK TESTS PASSED")
