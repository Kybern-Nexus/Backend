"""Durable conditional release preserves native facts without inventing bank approval."""

# Imported fixtures register the isolated commerce dependency chain.
# ruff: noqa: F401
import asyncio
from dataclasses import FrozenInstanceError
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import OutboxEvent, PersistedDeadline
from api.modules.commerce import release_orchestration as orch
from api.modules.commerce.execution_models import ItemRelease
from api.modules.commerce.orchestration_models import (
    FinanceCase,
    ReleaseIntent,
    ReleaseResponse,
)
from verification.test_guarded_item_release import Source, balances, fact
from verification.test_receipt_confirmation import confirm, received, selection
from verification.test_fulfilment_lifecycle import (
    buyer_cart,
    catalog,
    chat,
    funded,
    identity,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


def prepare(scope, source=None, *, at=None):
    with scope.ctx[0].begin() as db:
        row = orch.prepare(
            db,
            scope.item_id,
            source,
            now=at or scope.handed_at + timedelta(seconds=2),
        )
        return row.id if row else None


def event_for(scope, ident):
    with scope.ctx[0]() as db:
        return db.scalar(
            select(OutboxEvent.id).where(
                OutboxEvent.event_type == "commerce.release.execute",
                OutboxEvent.refs["intent_id"].astext == str(ident),
            )
        )


def consume(scope, event_id, *, at=None):
    return jobs.consume(
        scope.ctx[0],
        event_id,
        {kind: orch.accept_event for kind in orch.EVENTS},
        now=at or scope.handed_at + timedelta(seconds=3),
    )


@pytest.fixture
def release_work(request, monkeypatch):
    # Bind this fixture exclusively to its synthetic coverage version.
    monkeypatch.setattr(orch, "COVERAGE_SOURCE", None)
    scope = request.getfixturevalue("received")
    confirm(scope, selection(scope.item_id, "1"))
    source = Source(scope, "1")
    ident = prepare(scope, source)
    assert ident is not None
    event = event_for(scope, ident)
    with scope.ctx[0]() as db:
        row = db.get(ReleaseIntent, ident)
        frozen = orch.Submission(
            provider=row.provider,
            reference=row.reference,
            item_id=row.item_id,
            coverage_version=row.coverage_version,
            cumulative_quantity=str(row.cumulative_quantity.normalize()),
            amount_minor=row.amount_minor,
        )
    return SimpleNamespace(
        scope=scope,
        source=source,
        ident=ident,
        event=event,
        frozen=frozen,
        at=scope.handed_at + timedelta(seconds=3),
    )


class FakeAdapter:
    """Fixed synthetic provider; no SDK, credential or network operation exists."""

    def __init__(self, context, *, timeout=False, lookup_empty=False):
        self.context = context
        self.provider = context.frozen.provider
        self.submits = 0
        self.lookups = 0
        self.requests = []
        self.timeout = timeout
        self.lookup_empty = lookup_empty
        self.on_submit = None
        self.approval = orch.item_release.TrustedRelease(
            provider=self.provider,
            event_id=str(uuid4()),
            operation_id="synthetic-release-" + str(context.ident),
            item_id=context.frozen.item_id,
            coverage_version=context.frozen.coverage_version,
            cumulative_quantity=context.frozen.cumulative_quantity,
            amount_minor=context.frozen.amount_minor,
            observed_at=context.at,
        )

    def result(self):
        return orch.Result(
            provider=self.provider,
            reference=self.context.frozen.reference,
            event_id=self.approval.event_id,
            outcome="approved",
            observed_at=self.approval.observed_at,
            approval=self.approval,
        )

    async def submit(self, request):
        self.submits += 1
        self.requests.append(request)
        assert request == self.context.frozen
        if self.on_submit:
            self.on_submit()
        if self.timeout:
            raise TimeoutError("Synthetic provider timeout")
        return self.result()

    async def lookup(self, reference):
        self.lookups += 1
        assert reference == self.context.frozen.reference
        return None if self.lookup_empty else self.result()


def process(context, adapter=None, *, at=None, event=None, source=None):
    return asyncio.run(
        orch.process_event(
            context.scope.ctx[0],
            event or context.event,
            adapters={} if adapter is None else {adapter.provider: adapter},
            source=context.source if source is None else source,
            now=at or context.at,
        )
    )


def recover(context):
    with context.scope.ctx[0]() as db:
        row = db.get(ReleaseIntent, context.ident)
        deadline = db.get(PersistedDeadline, row.recovery_id)
        assert deadline and deadline.status == "pending"
        due, event = deadline.due_at, deadline.event_id
    jobs.promote_deadlines(context.scope.ctx[0], now=due)
    assert consume(context.scope, event, at=due) == "completed"
    return event, due


def observed(context, result, *, source=None, at=None):
    with context.scope.ctx[0].begin() as db:
        row = orch.observe(
            db,
            context.ident,
            result,
            context.source if source is None else source,
            now=at or context.at,
        )
        return row.state


def test_default_missing_coverage_creates_no_intent_or_sdk_work(request, monkeypatch):
    scope = request.getfixturevalue("received")
    confirm(scope, selection(scope.item_id, "1"))
    monkeypatch.setattr(orch, "COVERAGE_SOURCE", None)
    assert prepare(scope) is None
    with scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseIntent)
                .where(
                    ReleaseIntent.item_id == scope.item_id,
                )
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.event_type == "commerce.release.execute",
                )
            )
            == 0
        )
    assert balances(scope)["seller_available"] == 0


def test_frozen_intent_is_idempotent_and_emits_one_reference_only_outbox(release_work):
    context = release_work
    assert prepare(context.scope, context.source) == context.ident
    with context.scope.ctx[0]() as db:
        row = db.get(ReleaseIntent, context.ident)
        assert (
            row.state == "prepared" and row.submitted_at is None and row.attempts == 0
        )
        events = list(
            db.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.event_type == "commerce.release.execute",
                    OutboxEvent.refs["intent_id"].astext == str(context.ident),
                )
            )
        )
        assert len(events) == 1 and events[0].refs == {"intent_id": str(context.ident)}
    for change in [
        {"amount_minor": 1},
        {"coverage_version": uuid4()},
        {"reference": "changed-reference"},
        {"cumulative_quantity": Decimal("0.5")},
    ]:
        with pytest.raises(DBAPIError), context.scope.ctx[0].begin() as db:
            db.execute(
                update(ReleaseIntent)
                .where(ReleaseIntent.id == context.ident)
                .values(**change)
            )
    with pytest.raises(FrozenInstanceError):
        context.frozen.amount_minor = 1


def test_only_consumed_work_can_submit_and_unconfigured_provider_waits(release_work):
    context = release_work
    adapter = FakeAdapter(context)
    assert process(context, adapter) == "not_accepted"
    assert adapter.submits == adapter.lookups == 0
    assert consume(context.scope, context.event) == "completed"
    assert process(context) == "waiting_provider"
    with context.scope.ctx[0]() as db:
        row = db.get(ReleaseIntent, context.ident)
        assert (
            row.submitted_at is None and row.attempts == 0 and row.recovery_id is None
        )
    assert balances(context.scope)["seller_available"] == 0


def test_timeout_recovery_looks_up_and_never_resubmits_or_restarts_the_intent(
    release_work,
):
    context = release_work
    assert consume(context.scope, context.event) == "completed"
    adapter = FakeAdapter(context, timeout=True)
    before = balances(context.scope)
    assert process(context, adapter) == "unknown"
    assert balances(context.scope) == before
    # Even a newer coverage version cannot create another in-flight request.
    old_version = context.source.version
    context.source.version = uuid4()
    assert prepare(context.scope, context.source) == context.ident
    context.source.version = old_version
    recovery, due = recover(context)
    assert process(context, adapter, at=due, event=recovery) == "approved"
    assert adapter.submits == adapter.lookups == 1
    assert balances(context.scope)["seller_held"] == 0
    assert process(context, adapter, at=due, event=recovery) == "approved"
    assert adapter.submits == adapter.lookups == 1


def test_duplicate_original_delivery_cannot_burn_scheduled_lookup_budget(release_work):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context, timeout=True, lookup_empty=True)
    assert process(context, adapter) == "unknown"
    for _ in range(3):
        assert process(context, adapter) == "scheduled"
    with context.scope.ctx[0]() as db:
        row = db.get(ReleaseIntent, context.ident)
        assert row.attempts == 1 and row.recovery_id
    assert adapter.submits == 1 and adapter.lookups == 0


def test_pre_submit_coverage_change_cancels_without_sdk_or_money_movement(release_work):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context)
    context.source.version = uuid4()
    before = balances(context.scope)
    assert process(context, adapter) == "cancelled"
    assert adapter.submits == adapter.lookups == 0 and balances(context.scope) == before
    with context.scope.ctx[0]() as db:
        row = db.get(ReleaseIntent, context.ident)
        assert row.reason == "coverage_changed" and row.submitted_at is None
        assert row.attempts == 0 and row.recovery_id is None
    assert (
        prepare(context.scope, context.source, at=context.at + timedelta(seconds=1))
        != context.ident
    )


def test_late_approval_after_changed_coverage_retains_native_fact_and_financial_hold(
    release_work,
):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context)
    adapter.on_submit = lambda: setattr(context.source, "version", uuid4())
    before = balances(context.scope)
    assert process(context, adapter) == "needs_review"
    assert balances(context.scope) == before
    with context.scope.ctx[0]() as db:
        response = db.scalar(
            select(ReleaseResponse).where(ReleaseResponse.intent_id == context.ident)
        )
        case = db.scalar(
            select(FinanceCase).where(
                FinanceCase.target_kind == "release",
                FinanceCase.target_id == context.ident,
            )
        )
        assert response.facts == adapter.result().model_dump(mode="json")
        assert case.financial_hold and case.reason == "release_booking_blocked"
        assert case.state == "open"
        assert (
            db.scalar(
                select(func.count())
                .select_from(ItemRelease)
                .where(
                    ItemRelease.item_id == context.scope.item_id,
                )
            )
            == 0
        )
    assert prepare(context.scope, context.source) == context.ident
    assert process(context, adapter) == "needs_review"
    assert adapter.submits == 1 and adapter.lookups == 0


def test_exact_and_alias_provider_approval_book_one_cumulative_release(release_work):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context)
    assert process(context, adapter) == "approved"
    after = balances(context.scope)
    original = adapter.result()
    assert observed(context, original) == "approved"
    alias_event = str(uuid4())
    alias = original.model_copy(
        update={
            "event_id": alias_event,
            "approval": original.approval.model_copy(update={"event_id": alias_event}),
        }
    )
    assert observed(context, alias) == "approved"
    assert balances(context.scope) == after
    with context.scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ItemRelease)
                .where(
                    ItemRelease.item_id == context.scope.item_id,
                )
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseResponse)
                .where(
                    ReleaseResponse.intent_id == context.ident,
                )
            )
            == 2
        )


def test_changed_event_payload_is_retained_and_cannot_reverse_approved_money(
    release_work,
):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context)
    assert process(context, adapter) == "approved"
    before = balances(context.scope)
    changed = orch.Result(
        provider=adapter.provider,
        reference=context.frozen.reference,
        event_id=adapter.approval.event_id,
        outcome="failed",
        observed_at=context.at,
    )
    assert observed(context, changed) == "needs_review"
    assert balances(context.scope) == before
    with context.scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseResponse)
                .where(
                    ReleaseResponse.intent_id == context.ident,
                )
            )
            == 2
        )
        case = db.scalar(
            select(FinanceCase).where(FinanceCase.target_id == context.ident)
        )
        assert case.financial_hold and case.reason == "provider_event_conflict"


def test_worker_loss_leaves_committed_watchdog_and_recovers_with_lookup_only(
    release_work,
):
    context = release_work
    consume(context.scope, context.event)

    class Crash(FakeAdapter):
        async def submit(self, request):
            self.submits += 1
            with context.scope.ctx[0]() as db:
                row = db.get(ReleaseIntent, context.ident)
                assert row.submitted_at == context.at and row.lease_id
                assert db.get(PersistedDeadline, row.recovery_id).status == "pending"
            raise asyncio.CancelledError()

    adapter = Crash(context)
    with pytest.raises(asyncio.CancelledError):
        process(context, adapter)
    recovery, due = recover(context)
    safe = FakeAdapter(context)
    assert process(context, safe, at=due, event=recovery) == "approved"
    assert adapter.submits == 1 and safe.submits == 0 and safe.lookups == 1


def test_parallel_delivery_uses_one_lease_and_one_conditional_submission(release_work):
    context = release_work
    consume(context.scope, context.event)

    async def exercise():
        entered, finish = asyncio.Event(), asyncio.Event()

        class Blocking(FakeAdapter):
            async def submit(self, request):
                self.submits += 1
                entered.set()
                await finish.wait()
                return self.result()

        adapter = Blocking(context)
        first = asyncio.create_task(
            orch.process_event(
                context.scope.ctx[0],
                context.event,
                adapters={adapter.provider: adapter},
                source=context.source,
                now=context.at,
            )
        )
        await entered.wait()
        try:
            assert (
                await orch.process_event(
                    context.scope.ctx[0],
                    context.event,
                    adapters={adapter.provider: adapter},
                    source=context.source,
                    now=context.at,
                )
                == "busy"
            )
        finally:
            finish.set()
        assert await first == "approved" and adapter.submits == 1

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "mismatch", ["reference", "item", "coverage", "quantity", "amount"]
)
def test_normalized_provider_binding_mismatch_keeps_evidence_and_money_held(
    release_work, mismatch
):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context)
    result = adapter.result()
    if mismatch == "reference":
        result = result.model_copy(update={"reference": "different-provider-reference"})
    else:
        fields = {
            "item": {"item_id": uuid4()},
            "coverage": {"coverage_version": uuid4()},
            "quantity": {"cumulative_quantity": "0.5"},
            "amount": {"amount_minor": result.approval.amount_minor + 1},
        }[mismatch]
        result = result.model_copy(
            update={"approval": result.approval.model_copy(update=fields)}
        )

    class Mismatched(FakeAdapter):
        async def submit(self, request):
            self.submits += 1
            return result

    before = balances(context.scope)
    assert process(context, Mismatched(context)) == "needs_review"
    assert balances(context.scope) == before
    with context.scope.ctx[0]() as db:
        saved = db.scalar(
            select(ReleaseResponse).where(ReleaseResponse.intent_id == context.ident)
        )
        case = db.scalar(
            select(FinanceCase).where(FinanceCase.target_id == context.ident)
        )
        assert saved.facts == result.model_dump(mode="json")
        assert case.financial_hold and case.reason == "provider_binding_mismatch"


@pytest.mark.parametrize("mismatch", ["item", "coverage", "quantity", "amount"])
def test_already_approved_operation_still_rejects_changed_economic_alias(
    release_work, mismatch
):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context)
    assert process(context, adapter) == "approved"
    original = adapter.result()
    before = balances(context.scope)

    # A new provider event may alias the same unchanged economic operation.
    alias_id = str(uuid4())
    alias = original.model_copy(
        update={
            "event_id": alias_id,
            "approval": original.approval.model_copy(update={"event_id": alias_id}),
        }
    )
    assert observed(context, alias) == "approved"
    assert balances(context.scope) == before

    fields = {
        "item": {"item_id": uuid4()},
        "coverage": {"coverage_version": uuid4()},
        "quantity": {"cumulative_quantity": "0.5"},
        "amount": {"amount_minor": original.approval.amount_minor + 1},
    }[mismatch]
    changed_id = str(uuid4())
    changed = original.model_copy(
        update={
            "event_id": changed_id,
            "approval": original.approval.model_copy(
                update={"event_id": changed_id, **fields}
            ),
        }
    )
    assert changed.approval.operation_id == original.approval.operation_id
    assert observed(context, changed) == "needs_review"
    assert observed(context, changed) == "needs_review"
    assert balances(context.scope) == before
    with context.scope.ctx[0]() as db:
        saved = db.scalar(
            select(ReleaseResponse).where(
                ReleaseResponse.intent_id == context.ident,
                ReleaseResponse.event_id == changed_id,
            )
        )
        case = db.scalar(
            select(FinanceCase).where(
                FinanceCase.target_kind == "release",
                FinanceCase.target_id == context.ident,
            )
        )
        assert saved.facts == changed.model_dump(mode="json")
        assert case.financial_hold and case.reason == "provider_binding_mismatch"
        assert db.get(ReleaseIntent, context.ident).state == "needs_review"
        assert (
            db.scalar(
                select(func.count())
                .select_from(ItemRelease)
                .where(
                    ItemRelease.item_id == context.scope.item_id,
                )
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseResponse)
                .where(
                    ReleaseResponse.intent_id == context.ident,
                )
            )
            == 3
        )


def test_provider_result_requires_matching_top_level_approval_identity(release_work):
    adapter = FakeAdapter(release_work)
    payload = adapter.result().model_dump(mode="json")
    for changed in [
        {"event_id": str(uuid4())},
        {"provider": "different_provider"},
        {"observed_at": (release_work.at + timedelta(seconds=1)).isoformat()},
        {"outcome": "pending"},
        {"approval": None},
    ]:
        with pytest.raises(ValidationError):
            orch.Result.model_validate(payload | changed)


def test_retained_provider_observations_cannot_be_changed_or_deleted(release_work):
    context = release_work
    consume(context.scope, context.event)
    adapter = FakeAdapter(context)
    assert process(context, adapter) == "approved"
    for statement in [
        update(ReleaseResponse)
        .where(ReleaseResponse.intent_id == context.ident)
        .values(facts={}),
        delete(ReleaseResponse).where(ReleaseResponse.intent_id == context.ident),
    ]:
        with pytest.raises(DBAPIError), context.scope.ctx[0].begin() as db:
            db.execute(statement)
    with context.scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseResponse)
                .where(
                    ReleaseResponse.intent_id == context.ident,
                )
            )
            == 1
        )


@pytest.fixture(autouse=True)
def isolated_coverage_for_synthetic_source_tests(monkeypatch):
    monkeypatch.setattr(orch, "COVERAGE_SOURCE", None)


def reviewed(context, *, booked=False):
    adapter = FakeAdapter(context)
    consume(context.scope, context.event)
    if booked:
        assert process(context, adapter) == "approved"
    with context.scope.ctx[0].begin() as db:
        row = db.get(ReleaseIntent, context.ident)
        row.state = "needs_review"
        row.submitted_at = row.submitted_at or context.at
        row.reason = "release_booking_blocked"
        case = orch.open_case(
            db,
            "release",
            row.id,
            "lookup_budget_exhausted",
            financial_hold=True,
            now=context.at,
        )
        ident, revision = case.id, case.revision
    return adapter, ident, revision


def test_fresh_reconciliation_recognizes_booked_cash_without_crediting_twice(
    release_work,
):
    from api.modules.commerce.release_reconciliation import finish
    from api.modules.commerce.orchestration_models import ReleaseReconciliation

    context = release_work
    adapter, case_id, revision = reviewed(context, booked=True)
    before = balances(context.scope)
    context.source.version = (
        uuid4()
    )  # A later coverage snapshot must not duplicate the booked cash.
    with context.scope.ctx[0].begin() as db:
        result = finish(
            db,
            case_id,
            adapter.result(),
            expected_revision=revision,
            source=context.source,
            now=context.at + timedelta(seconds=2),
        )
        assert result == {
            "status": "resolved",
            "changed": True,
            "outcome": "already_booked",
        }
        assert not db.get(FinanceCase, case_id).financial_hold
        assert db.get(ReleaseIntent, context.ident).state == "cancelled"
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReleaseReconciliation)
                .where(ReleaseReconciliation.case_id == case_id)
            )
            == 1
        )
    assert balances(context.scope) == before
    with context.scope.ctx[0].begin() as db:
        assert finish(
            db,
            case_id,
            adapter.result(),
            expected_revision=revision + 1,
            source=context.source,
            now=context.at + timedelta(seconds=3),
        ) == {"status": "resolved", "changed": False}
    assert balances(context.scope) == before


def test_reconciliation_books_missing_release_past_its_own_hold_only(release_work):
    from api.modules.commerce.release_reconciliation import finish

    context = release_work
    adapter, case_id, revision = reviewed(context)
    with context.scope.ctx[0].begin() as db:
        assert orch.item_release.assess(
            db,
            db.get(orch.CheckoutOrder, context.scope.ident),
            db.get(orch.LedgerItem, context.scope.item_id),
            context.source,
            now=context.at,
        )["blockers"] == ["financial_reconciliation_required"]
        result = finish(
            db,
            case_id,
            adapter.result(),
            expected_revision=revision,
            source=context.source,
            now=context.at + timedelta(seconds=2),
        )
        assert result["status"] == "resolved" and result["outcome"] == "booked"
        assert not db.get(FinanceCase, case_id).financial_hold
        assert db.get(ReleaseIntent, context.ident).state == "approved"
    assert balances(context.scope)["seller_available"] == context.frozen.amount_minor


@pytest.mark.parametrize("obstacle", ["coverage", "other_hold", "amount", "pending"])
def test_reconciliation_never_clears_unresolved_or_mismatched_evidence(
    release_work, obstacle
):
    from api.modules.commerce.release_reconciliation import finish

    context = release_work
    adapter, case_id, revision = reviewed(context)
    result = adapter.result()
    before = balances(context.scope)
    if obstacle == "coverage":
        context.source.version = uuid4()
    if obstacle == "amount":
        result = result.model_copy(
            update={
                "approval": result.approval.model_copy(
                    update={"amount_minor": result.approval.amount_minor + 1}
                )
            }
        )
    if obstacle == "pending":
        result = result.model_copy(update={"outcome": "pending", "approval": None})
    with context.scope.ctx[0].begin() as db:
        if obstacle == "other_hold":
            db.add(
                FinanceCase(
                    id=uuid4(),
                    target_kind="release",
                    target_id=uuid4(),
                    store_id=db.get(FinanceCase, case_id).store_id,
                    provider=context.frozen.provider,
                    reason="provider_event_conflict",
                    state="open",
                    financial_hold=True,
                    revision=0,
                    created_at=context.at,
                )
            )
            db.flush()
        outcome = finish(
            db,
            case_id,
            result,
            expected_revision=revision,
            source=context.source,
            now=context.at + timedelta(seconds=2),
        )
        assert outcome["status"] == "review_required" and not outcome["changed"]
        if obstacle in {"coverage", "other_hold"}:
            assert outcome["check"] == "current_coverage_blocked"
        assert db.get(FinanceCase, case_id).financial_hold
        assert db.get(ReleaseIntent, context.ident).state == "needs_review"
    assert balances(context.scope) == before


def test_repeated_financial_hold_reopens_a_previously_resolved_case(release_work):
    context = release_work
    _, case_id, _ = reviewed(context)
    with context.scope.ctx[0].begin() as db:
        row = db.get(FinanceCase, case_id)
        row.state = "resolved"  # Reproduce the historical resolved+held inconsistency.
        db.flush()
        revision = row.revision
        reopened = orch.open_case(
            db,
            "release",
            context.ident,
            "release_booking_blocked",
            financial_hold=True,
            now=context.at + timedelta(seconds=1),
        )
        assert (
            reopened.financial_hold
            and reopened.state == "open"
            and reopened.revision == revision + 1
        )
        orch.open_case(
            db,
            "release",
            context.ident,
            "release_booking_blocked",
            financial_hold=True,
            now=context.at + timedelta(seconds=2),
        )
        assert reopened.revision == revision + 1


def test_reconciliation_proof_is_immutable_and_cannot_use_a_wrong_case_revision(
    release_work,
):
    from api.modules.commerce.release_reconciliation import finish
    from api.modules.commerce.orchestration_models import ReleaseReconciliation

    context = release_work
    adapter, case_id, revision = reviewed(context, booked=True)
    with context.scope.ctx[0].begin() as db:
        assert (
            finish(
                db,
                case_id,
                adapter.result(),
                expected_revision=revision,
                source=context.source,
                now=context.at + timedelta(seconds=2),
            )["status"]
            == "resolved"
        )
        proof = db.scalar(
            select(ReleaseReconciliation).where(
                ReleaseReconciliation.case_id == case_id
            )
        )
        proof_id = proof.id
    with pytest.raises(DBAPIError), context.scope.ctx[0].begin() as db:
        db.execute(
            update(ReleaseReconciliation)
            .where(ReleaseReconciliation.id == proof_id)
            .values(outcome="booked")
        )
    with pytest.raises(DBAPIError), context.scope.ctx[0].begin() as db:
        db.execute(
            delete(ReleaseReconciliation).where(ReleaseReconciliation.id == proof_id)
        )
    with pytest.raises(DBAPIError), context.scope.ctx[0].begin() as db:
        old = db.get(ReleaseReconciliation, proof_id)
        db.add(
            ReleaseReconciliation(
                id=uuid4(),
                case_id=case_id,
                case_revision=revision + 1,
                response_id=old.response_id,
                release_id=old.release_id,
                outcome="already_booked",
                recorded_at=context.at + timedelta(seconds=3),
            )
        )
        db.flush()
