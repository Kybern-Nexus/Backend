"""Cookie-owned unpaid orders; buyer responses never contain private estimates."""

from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user, check_csrf, PRIVATE
from api.v1.database.db import get_db
from api.modules.catalog.observability import observed
from . import orders
from .order_models import CheckoutOrder
from .refund_execution import enqueue as prepare_refunds

router = APIRouter(prefix="/api/v1/commerce", tags=["Checkout orders"])


@router.post("/cart/checkouts/{review_id}/submit", status_code=201)
@observed("checkout.submit")
def submit(
    review_id: UUID,
    body: orders.Submit,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = orders.submit(db, user.id, review_id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/orders")
def listing(
    response: Response,
    page: int = Query(default=1, ge=1, le=500),
    state: Literal[
        "all",
        "unpaid",
        "cancelled",
        "expired",
        "payment_pending",
        "paid",
        "refund_required",
        "refunded",
    ] = "all",
    q: str = Query(default="", max_length=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return orders.listing(db, user.id, page=page, state=state, query=q)


@router.get("/orders/{order_id}")
def read(
    order_id: str,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    try:
        ident = UUID(order_id)
    except ValueError:
        ident = db.scalar(
            select(CheckoutOrder.id).where(
                CheckoutOrder.reference == order_id.strip(),
                CheckoutOrder.buyer_id == user.id,
            )
        )
        if not ident:
            raise HTTPException(404, "Order not found") from None
    return orders.read(db, user.id, ident)


@router.post("/orders/{order_id}/cancel")
@observed("checkout.cancel_unpaid")
def cancel(
    order_id: UUID,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = orders.cancel(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/validate")
@observed("checkout.order_validate")
def validate(
    order_id: UUID,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = orders.validate(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/payment")
def initiate_payment(
    order_id: UUID,
    body: orders.Submit,
    request: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    from fastapi import HTTPException

    check_csrf(request, db)
    orders.owned(db, user.id, order_id)
    raise HTTPException(
        503, "Payment is not available yet. No charge was initiated.", headers=PRIVATE
    )


from . import receipts
from . import cancellations
from . import disputes
from . import revised_deals as retention


@router.get("/orders/{order_id}/disputes")
def list_disputes(order_id: UUID, response: Response, page: int = Query(default=1, ge=1, le=500),
    user=Depends(current_user), db: Session = Depends(get_db)):
    order, _ = disputes.access(db, user, order_id)
    response.headers.update(PRIVATE)
    return disputes.listing(db, order, page=page)


@router.post(
    "/orders/{order_id}/cancellations/{request_id}/revised-deals", status_code=201
)
def propose_revised_deal(
    order_id: UUID,
    request_id: UUID,
    body: retention.Propose,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = retention.proposal(db, user, order_id, request_id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post(
    "/orders/{order_id}/cancellations/{request_id}/revised-deals/{proposal_id}/accept"
)
def accept_revised_deal(
    order_id: UUID,
    request_id: UUID,
    proposal_id: UUID,
    body: retention.Command,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = retention.accept(db, user.id, order_id, request_id, proposal_id, body)
    prepare_refunds(db,order_id,body.client_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/orders/{order_id}/disputes/{case_id}")
def dispute_detail(
    order_id: UUID,
    case_id: UUID,
    response: Response,
    messages_page: int = Query(default=1, ge=1, le=10000),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    _, case = disputes.access(db, user, order_id, case_id)
    response.headers.update(PRIVATE)
    return disputes.view(db, case, page=messages_page)


@router.post("/orders/{order_id}/disputes", status_code=201)
def open_dispute(
    order_id: UUID,
    body: disputes.OpenCase,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = disputes.open_case(db, user.id, order_id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/disputes/{case_id}/statements", status_code=201)
def dispute_statement(
    order_id: UUID,
    case_id: UUID,
    body: disputes.Statement,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = disputes.statement(db, user, order_id, case_id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/disputes/{case_id}/support")
def dispute_support(
    order_id: UUID,
    case_id: UUID,
    body: disputes.Command,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = disputes.escalate(db, user, order_id, case_id, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/cancellations", status_code=201)
def request_cancellation(
    order_id: UUID,
    body: cancellations.Request,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    cancellations.request(db, user.id, order_id, body)
    prepare_refunds(db,order_id,body.client_id)
    result = orders.read(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/cancellations/{request_id}/cancel-now")
def cancel_after_wait(
    order_id: UUID,
    request_id: UUID,
    body: cancellations.Command,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    cancellations.end_wait(db, user.id, order_id, request_id, body)
    prepare_refunds(db,order_id,body.client_id)
    result = orders.read(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/receipt")
def confirm_receipt(
    order_id: UUID,
    body: receipts.Confirm,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    receipts.confirm(db, user.id, order_id, body)
    result = orders.read(db, user.id, order_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/orders/{order_id}/disputes/{case_id}/evidence/{client_id}", status_code=201)
async def upload_dispute_evidence(order_id: UUID, case_id: UUID, client_id: UUID,
    request: Request, response: Response, user=Depends(current_user), db: Session=Depends(get_db)):
    from . import evidence
    from api.v1.utils.config import settings
    check_csrf(request,db)
    disputes.access(db,user,order_id,case_id)
    if request.headers.get("content-type", "").split(";")[0].lower() not in evidence.limits()["accepted_types"]:
        orders.reject("Use a JPEG, PNG or WebP photo",415)
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>settings.DISPUTE_PHOTO_MAX_BYTES:
            orders.reject("Evidence photo exceeds the upload size limit",413)
        raw.extend(chunk)
    from starlette.concurrency import run_in_threadpool
    result=await run_in_threadpool(evidence.upload,db,user,order_id,case_id,client_id,bytes(raw))
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/orders/{order_id}/disputes/{case_id}/evidence/{evidence_id}")
def download_dispute_evidence(order_id: UUID,case_id: UUID,evidence_id: UUID,
    user=Depends(current_user),db: Session=Depends(get_db)):
    from . import evidence
    raw=evidence.read(db,user,order_id,case_id,evidence_id)
    return Response(content=raw,media_type="image/webp",headers={**PRIVATE,
        "Content-Disposition": 'attachment; filename="case-evidence.webp"',
        "X-Content-Type-Options":"nosniff", "Content-Security-Policy":"default-src 'none'; sandbox"})


from . import resolutions

@router.post("/orders/{order_id}/disputes/{case_id}/resolutions",status_code=201)
def propose_dispute_resolution(order_id:UUID,case_id:UUID,body:resolutions.Propose,
    request:Request,response:Response,user=Depends(current_user),db:Session=Depends(get_db)):
    check_csrf(request,db)
    result=resolutions.propose(db,user,order_id,case_id,body)
    db.commit();response.headers.update(PRIVATE)
    return result

@router.post("/orders/{order_id}/disputes/{case_id}/resolutions/{proposal_id}/accept",status_code=201)
def accept_dispute_resolution(order_id:UUID,case_id:UUID,proposal_id:UUID,body:resolutions.Accept,
    request:Request,response:Response,user=Depends(current_user),db:Session=Depends(get_db)):
    check_csrf(request,db)
    result=resolutions.accept(db,user,order_id,case_id,proposal_id,body)
    prepare_refunds(db,order_id,body.client_id)
    db.commit();response.headers.update(PRIVATE)
    return result


from . import human_decisions

@router.post('/orders/{order_id}/disputes/{case_id}/decision-reviews',status_code=201)
def request_decision_review(order_id:UUID,case_id:UUID,body:human_decisions.Review,
    request:Request,response:Response,user=Depends(current_user),db:Session=Depends(get_db)):
    check_csrf(request,db)
    result=human_decisions.request_review(db,user,order_id,case_id,body)
    db.commit();response.headers.update(PRIVATE)
    return result

@router.post('/support/disputes/{case_id}/decisions',status_code=201)
def human_case_decision(case_id:UUID,body:human_decisions.Decision,
    request:Request,response:Response,user=Depends(current_user),db:Session=Depends(get_db)):
    check_csrf(request,db)
    result=human_decisions.decide(db,user,case_id,body)
    db.commit();response.headers.update(PRIVATE)
    return result

@router.post('/support/disputes/{case_id}/reviews/{review_id}',status_code=201)
def human_case_review(case_id:UUID,review_id:UUID,body:human_decisions.ReviewDecision,
    request:Request,response:Response,user=Depends(current_user),db:Session=Depends(get_db)):
    check_csrf(request,db)
    result=human_decisions.review(db,user,case_id,review_id,body)
    db.commit();response.headers.update(PRIVATE)
    return result

@router.get('/support/disputes/{case_id}')
def human_case_detail(case_id:UUID,response:Response,user=Depends(current_user),db:Session=Depends(get_db)):
    case=db.get(disputes.DisputeCase,case_id)
    human_decisions.require(db,user,case,'read')
    response.headers.update(PRIVATE)
    return disputes.view(db,case)


@router.get('/support/disputes/{case_id}/evidence/{evidence_id}')
def human_case_photo(case_id:UUID,evidence_id:UUID,user=Depends(current_user),db:Session=Depends(get_db)):
    from . import evidence
    case=db.get(disputes.DisputeCase,case_id)
    human_decisions.require(db,user,case,'read')
    raw=evidence.read_payload(db,case,evidence_id)
    return Response(content=raw,media_type='image/webp',headers={**PRIVATE,'Content-Disposition':'attachment; filename="case-evidence.webp"','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; sandbox"})


from . import returns

@router.post('/orders/{order_id}/disputes/{case_id}/returns', status_code=201)
def propose_return(order_id: UUID, case_id: UUID, body: returns.Propose,
    request: Request, response: Response, user=Depends(current_user), db: Session=Depends(get_db)):
    check_csrf(request, db)
    result=returns.execute(db,user,order_id,case_id,'proposed',body)
    db.commit();response.headers.update(PRIVATE)
    return result

@router.post('/orders/{order_id}/disputes/{case_id}/returns/{proposal_id}/accept', status_code=201)
def accept_return(order_id: UUID, case_id: UUID, proposal_id: UUID, body: returns.Acknowledge,
    request: Request, response: Response, user=Depends(current_user), db: Session=Depends(get_db)):
    check_csrf(request, db)
    result=returns.execute(db,user,order_id,case_id,'accepted',body,proposal_id=proposal_id)
    db.commit();response.headers.update(PRIVATE)
    return result

@router.post('/orders/{order_id}/disputes/{case_id}/returns/confirm-receipt', status_code=201)
def confirm_return(order_id: UUID, case_id: UUID, body: returns.Acknowledge,
    request: Request, response: Response, user=Depends(current_user), db: Session=Depends(get_db)):
    check_csrf(request, db)
    result=returns.execute(db,user,order_id,case_id,'seller_confirmed',body)
    prepare_refunds(db,order_id,body.client_id)
    db.commit();response.headers.update(PRIVATE)
    return result

@router.post('/orders/{order_id}/disputes/{case_id}/returns/report-problem', status_code=201)
def problem_return(order_id: UUID, case_id: UUID, body: returns.Problem,
    request: Request, response: Response, user=Depends(current_user), db: Session=Depends(get_db)):
    check_csrf(request, db)
    result=returns.execute(db,user,order_id,case_id,'seller_problem',body)
    db.commit();response.headers.update(PRIVATE)
    return result
