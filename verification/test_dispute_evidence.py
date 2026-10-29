"""Participant-only image evidence is bounded, encrypted and financially inert."""

# ruff: noqa: F401
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from PIL import Image
from sqlalchemy import select, func, update, delete
from sqlalchemy.exc import DBAPIError
from api.modules.commerce import evidence, disputes
from api.modules.commerce.evidence_models import DisputeEvidence
from api.modules.commerce.dispute_models import DisputeEntry
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings
from verification.test_item_disputes import (
    funded_fixture,
    paid_dispute_scope,
    buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
    open_dispute,
    balances,
)

pytestmark = pytest.mark.integration


def image(color="red"):
    result = BytesIO()
    value = Image.new("RGB", (100, 80), color)
    exif = Image.Exif()
    exif[0x010E] = "PRIVATE_CAMERA_DESCRIPTION"
    value.save(result, format="JPEG", exif=exif)
    return result.getvalue()


def upload(scope, case, raw=None, *, client=None, actor=None):
    ctx, order, *_ = scope
    with ctx[0].begin() as db:
        return evidence.upload(
            db,
            db.get(User, actor or ctx[2]),
            UUID(order["id"]),
            UUID(case["id"]),
            client or uuid4(),
            raw or image(),
            now=case["opened_at"] + timedelta(seconds=1),
        )


def test_photo_is_private_metadata_free_encrypted_and_financially_inert(funded):
    case = open_dispute(funded)
    before = balances(funded)
    photo = upload(funded, case)
    assert photo["media_type"] == "image/webp" and photo["width"] == 100
    with funded[0][0]() as db:
        row = db.get(DisputeEvidence, UUID(photo["id"]))
        assert "PRIVATE_CAMERA_DESCRIPTION" not in row.ciphertext
        assert image().hex() not in row.ciphertext
        for actor in (funded[0][1], funded[0][2]):
            raw = evidence.read(
                db, db.get(User, actor), UUID(funded[1]["id"]), UUID(case["id"]), row.id
            )
            with Image.open(BytesIO(raw)) as decoded:
                assert decoded.format == "WEBP" and not decoded.getexif()
        view = disputes.view(db, db.get(disputes.DisputeCase, UUID(case["id"])))
        assert view["escalation_due_at"] == case["escalation_due_at"]
        assert view["messages"][-1]["evidence"][0]["id"] == photo["id"]
        assert "ciphertext" not in str(view) and "sha256" not in str(view)
    assert balances(funded) == before


def test_same_command_replays_but_changed_photo_or_author_conflicts(funded):
    case = open_dispute(funded)
    client = uuid4()
    first = upload(funded, case, client=client)
    assert upload(funded, case, client=client) == first
    for kwargs in ({"raw": image("blue")}, {"actor": funded[0][1]}):
        with pytest.raises(HTTPException) as error:
            upload(funded, case, client=client, **kwargs)
        assert error.value.status_code == 409


def test_cross_owner_and_case_cannot_read_photo(funded):
    case = open_dispute(funded)
    photo = upload(funded, case)
    with funded[0][0]() as db:
        for case_id, actor in [
            (uuid4(), funded[0][2]),
            (UUID(case["id"]), uuid4()),
        ]:
            with pytest.raises(HTTPException) as error:
                evidence.read(
                    db,
                    SimpleNamespace(id=actor),
                    UUID(funded[1]["id"]),
                    case_id,
                    UUID(photo["id"]),
                )
            assert error.value.status_code == 404


@pytest.mark.parametrize(
    "raw",
    [b"<svg><script>alert(1)</script></svg>", b"%PDF-1.7 not a photo", b"not a jpeg"],
)
def test_active_or_invalid_content_is_rejected_before_audit(funded, raw):
    case = open_dispute(funded)
    with pytest.raises(HTTPException) as error:
        upload(funded, case, raw)
    assert error.value.status_code == 422
    with funded[0][0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(DisputeEvidence)
                .where(DisputeEvidence.case_id == UUID(case["id"]))
            )
            == 0
        )


def test_raw_size_pixel_and_animation_limits():
    with pytest.raises(HTTPException) as error:
        evidence.normalize(b"x" * (settings.DISPUTE_PHOTO_MAX_BYTES + 1))
    assert error.value.status_code == 413
    output = BytesIO()
    Image.new("RGB", (4001, 4001)).save(output, format="PNG")
    with pytest.raises(HTTPException):
        evidence.normalize(output.getvalue())
    output = BytesIO()
    Image.new("RGB", (10, 10), "red").save(
        output,
        format="PNG",
        save_all=True,
        append_images=[Image.new("RGB", (10, 10), "blue")],
    )
    with pytest.raises(HTTPException):
        evidence.normalize(output.getvalue())


def test_capacity_and_exact_replay_at_capacity(funded, monkeypatch):
    case = open_dispute(funded)
    client = uuid4()
    monkeypatch.setattr(settings, "DISPUTE_PHOTOS_PER_CASE", 1)
    first = upload(funded, case, client=client)
    assert upload(funded, case, client=client) == first
    with pytest.raises(HTTPException):
        upload(funded, case)


def test_concurrent_identical_photo_has_one_entry_and_blob(funded):
    case = open_dispute(funded)
    client = uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda _: upload(funded, case, client=client), range(2)))
    assert rows[0] == rows[1]
    with funded[0][0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(DisputeEvidence)
                .where(DisputeEvidence.case_id == UUID(case["id"]))
            )
            == 1
        )


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_evidence_is_immutable(funded, operation):
    case = open_dispute(funded)
    photo = upload(funded, case)
    with pytest.raises(DBAPIError), funded[0][0].begin() as db:
        query = (
            delete(DisputeEvidence)
            if operation == "delete"
            else update(DisputeEvidence).values(ciphertext="substitute")
        )
        db.execute(query.where(DisputeEvidence.id == UUID(photo["id"])))


def test_failed_transaction_leaves_no_photo_or_audit(funded):
    case = open_dispute(funded)
    client = uuid4()
    with pytest.raises(RuntimeError), funded[0][0].begin() as db:
        evidence.upload(
            db,
            db.get(User, funded[0][2]),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            client,
            image(),
            now=case["opened_at"] + timedelta(seconds=1),
        )
        raise RuntimeError("synthetic rollback")
    with funded[0][0]() as db:
        assert (
            db.scalar(
                select(DisputeEntry.id).where(
                    DisputeEntry.case_id == UUID(case["id"]),
                    DisputeEntry.client_id == client,
                )
            )
            is None
        )


def test_ciphertext_is_bound_to_exact_attachment(funded):
    case = open_dispute(funded)
    a = upload(funded, case)
    b = upload(funded, case)
    from api.modules.conversations.crypto import open_text

    with funded[0][0]() as db:
        first = db.get(DisputeEvidence, UUID(a["id"]))
        second = db.get(DisputeEvidence, UUID(b["id"]))
        scope = db.get(disputes.DisputeCase, UUID(case["id"]))
        with pytest.raises(HTTPException):
            open_text(first.ciphertext, evidence.binding(scope, second))


def test_foreign_upload_is_denied_before_image_decode(funded, monkeypatch):
    case = open_dispute(funded)

    def must_not_decode(_):
        raise AssertionError("Unauthorized image decode")

    monkeypatch.setattr(evidence, "normalize", must_not_decode)
    with pytest.raises(HTTPException) as error, funded[0][0].begin() as db:
        evidence.upload(
            db,
            SimpleNamespace(id=uuid4()),
            UUID(funded[1]["id"]),
            UUID(case["id"]),
            uuid4(),
            b"hostile",
        )
    assert error.value.status_code == 404


def test_order_limit_applies_across_cases_without_breaking_replay(funded, monkeypatch):
    from verification.test_item_disputes import opening

    first = open_dispute(funded, opening(funded[4], "0.25"))
    second = open_dispute(funded, opening(funded[4], "0.25"))
    monkeypatch.setattr(settings, "DISPUTE_PHOTOS_PER_ORDER", 1)
    client = uuid4()
    photo = upload(funded, first, client=client)
    with pytest.raises(HTTPException):
        upload(funded, second)
    assert upload(funded, first, client=client) == photo


def test_direct_insert_cannot_attach_a_statement_from_another_case(funded):
    from verification.test_item_disputes import opening

    first = open_dispute(funded, opening(funded[4], "0.25"))
    second = open_dispute(funded, opening(funded[4], "0.25"))
    photo = upload(funded, first)
    with pytest.raises(DBAPIError), funded[0][0].begin() as db:
        original = db.get(DisputeEvidence, UUID(photo["id"]))
        copied = {
            column.name: getattr(original, column.name)
            for column in DisputeEvidence.__table__.columns
        }
        copied.update(id=uuid4(), case_id=UUID(second["id"]))
        db.add(DisputeEvidence(**copied))
        db.flush()
