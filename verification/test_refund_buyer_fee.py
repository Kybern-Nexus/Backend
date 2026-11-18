"""Buyer-paid fees are disclosed, consented, fenced and reconciled at exact net."""
# ruff: noqa: F401
from uuid import UUID, uuid4
from datetime import timedelta
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from api.modules.commerce import refund_execution as core
from api.modules.commerce.after_sales_models import RefundOperation
from api.infrastructure.jobs.models import utcnow
from verification.test_refund_contracts import refund_scope, funded_fixture, paid_dispute_scope, open_dispute, opening, buyer_cart, catalog, chat, identity, prepared, scenario, work, quotation, fact, balances

pytestmark = pytest.mark.integration


def quoted(scope):
    sale, case, account, _ = scope
    _, quote = quotation(scope)
    quote = quote.model_copy(update={'buyer_withdrawal_fee_minor':1075,'confirmation_required':True})
    with sale[0][0].begin() as db:
        result = core.prepare(db, UUID(sale[1]['id']), UUID(account['id']), 'dispute', UUID(case['id']), quote, uuid4())
        ident = db.scalar(select(RefundOperation.id).where(RefundOperation.reference == result['reference']))
    return ident, result


def consent(scope, dto):
    return core.ConfirmWithdrawal(client_id=uuid4(), quote_version=dto['quote_version'], acknowledged=True)


def test_no_submit_without_exact_buyer_confirmation(refund_scope):
    sale, *_ = refund_scope
    ident, dto = quoted(refund_scope)
    assert dto['state'] == 'awaiting_confirmation' and dto['confirmation_required']
    assert dto['buyer_receives_minor'] == dto['amount_minor']-1075
    with sale[0][0].begin() as db: assert core.claim(db, ident) is None
    command = consent(refund_scope, dto)
    with sale[0][0].begin() as db:
        confirmed = core.confirm_withdrawal(db, sale[0][2], UUID(sale[1]['id']), dto['reference'], command)
        assert confirmed['state'] == 'prepared'
        assert core.confirm_withdrawal(db, sale[0][2], UUID(sale[1]['id']), dto['reference'], command) == confirmed
        request = core.claim(db, ident)
        assert request.buyer_withdrawal_fee_minor == 1075


def test_fee_quote_wrong_owner_or_changed_version_is_rejected(refund_scope):
    sale, *_ = refund_scope
    ident, dto = quoted(refund_scope)
    with sale[0][0].begin() as db:
        with pytest.raises(HTTPException): core.confirm_withdrawal(db, sale[0][1], UUID(sale[1]['id']), dto['reference'], consent(refund_scope, dto))
        altered = consent(refund_scope, dto).model_copy(update={'quote_version':'f'*64})
        with pytest.raises(HTTPException): core.confirm_withdrawal(db, sale[0][2], UUID(sale[1]['id']), dto['reference'], altered)
        assert db.get(RefundOperation, ident).state == 'awaiting_confirmation'


def test_exact_consented_net_books_full_refund_scope_once(refund_scope):
    sale, *_ = refund_scope
    ident, dto = quoted(refund_scope)
    with sale[0][0].begin() as db:
        core.confirm_withdrawal(db, sale[0][2], UUID(sale[1]['id']), dto['reference'], consent(refund_scope,dto))
        core.claim(db,ident)
    result = fact(refund_scope,ident,net=dto['buyer_receives_minor'])
    with sale[0][0].begin() as db:
        assert core.observe(db,ident,result)['refund_completed']
        assert core.observe(db,ident,result)['bank_net_confirmed_minor'] == dto['buyer_receives_minor']


def test_expired_quote_never_authorizes_an_outbound_payment(refund_scope):
    sale, *_ = refund_scope
    ident,dto = quoted(refund_scope)
    with sale[0][0].begin() as db:
        result = core.confirm_withdrawal(db,sale[0][2],UUID(sale[1]['id']),dto['reference'],consent(refund_scope,dto),now=dto['quote_expires_at']+timedelta(seconds=1))
        assert result['state']=='cancelled' and core.claim(db,ident) is None


def test_database_rejects_fee_or_state_changes_without_consent(refund_scope):
    from sqlalchemy import update
    from sqlalchemy.exc import SQLAlchemyError
    sale, *_ = refund_scope
    ident,dto = quoted(refund_scope)
    with sale[0][0].begin() as db:
        for values in [{'state':'prepared'}, {'buyer_withdrawal_fee_minor':1}]:
            with pytest.raises(SQLAlchemyError):
                with db.begin_nested(): db.execute(update(RefundOperation).where(RefundOperation.id==ident).values(**values))
        assert db.get(RefundOperation,ident).state=='awaiting_confirmation'


def test_wrong_bank_net_cannot_complete_consented_refund(refund_scope):
    sale, *_ = refund_scope
    ident,dto = quoted(refund_scope)
    with sale[0][0].begin() as db:
        core.confirm_withdrawal(db,sale[0][2],UUID(sale[1]['id']),dto['reference'],consent(refund_scope,dto))
        core.claim(db,ident)
    wrong = fact(refund_scope,ident,net=dto['buyer_receives_minor']-1)
    with sale[0][0].begin() as db:
        result=core.observe(db,ident,wrong)
        assert result['state']=='needs_review' and not result['refund_completed']


def test_expiry_sweep_releases_only_unsubmitted_quote_reservations(refund_scope):
    sale, *_ = refund_scope
    ident,dto = quoted(refund_scope)
    with sale[0][0].begin() as db:
        assert core.expire_unconfirmed(db,UUID(sale[1]['id']),now=dto['quote_expires_at']+timedelta(seconds=1)) == 1
        assert db.get(RefundOperation,ident).state=='cancelled'
        assert core.expire_unconfirmed(db,UUID(sale[1]['id']),now=dto['quote_expires_at']+timedelta(seconds=2)) == 0
