"""Trusted operator-only provisioning. No public API or self-service staff grants."""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.admin.models import AdminUser
from api.modules.commerce.dispute_models import DisputeCase
from api.modules.support import access, work
from api.modules.support.models import StaffAudit, StaffWork
from api.v1.app.user.models.user_model import User
from api.v1.database import registry  # noqa: F401,E402
from api.v1.database.db import SessionLocal
from api.v1.utils.passwords import pwd_context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "invite",
            "revoke",
            "reset-mfa",
            "assign",
            "unassign",
            "sync",
            "queue",
            "assign-work",
            "unassign-work",
            "permissions",
            "reinvite",
            "audit",
            "cases",
        ],
    )
    parser.add_argument("--email")
    parser.add_argument("--first-name", default="Platform")
    parser.add_argument("--last-name", default="Admin")
    parser.add_argument("--role", default="Super Admin")
    parser.add_argument("--password")
    parser.add_argument("--work-reference")
    parser.add_argument("--query", default="")
    parser.add_argument(
        "--operator-ref",
        required=True,
        help="Accountable operator/change-ticket reference; never a secret",
    )
    parser.add_argument(
        "--permission", action="append", choices=sorted(access.PERMISSIONS), default=[]
    )
    parser.add_argument(
        "--case-reference", help="Public dispute reference, not a database ID"
    )
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        if args.action in {"sync", "queue", "cases"}:
            if args.action == "sync":
                work.sync(db)
            if args.action == "cases":
                from sqlalchemy import or_

                from api.v1.app.store.models.store_model import Store

                query = (
                    select(
                        DisputeCase, Store.store_name, User.first_name, User.last_name
                    )
                    .join(Store, Store.id == DisputeCase.store_id)
                    .join(User, User.id == DisputeCase.buyer_id)
                )
                if args.query:
                    query = query.where(
                        or_(
                            DisputeCase.reference.ilike("%" + args.query + "%"),
                            Store.store_name.ilike("%" + args.query + "%"),
                            User.first_name.ilike("%" + args.query + "%"),
                            User.last_name.ilike("%" + args.query + "%"),
                        )
                    )
                rows = [
                    {
                        "reference": c.reference,
                        "store": name,
                        "buyer": first + " " + last,
                    }
                    for c, name, first, last in db.execute(
                        query.order_by(DisputeCase.opened_at).limit(100)
                    )
                ]
            else:
                rows = []
                from api.modules.commerce.orchestration_models import FinanceCase
                from api.modules.engagement.review_models import Review
                from api.v1.app.store.models.store_model import Store

                query = select(StaffWork).order_by(StaffWork.created_at)
                if args.query:
                    query = query.where(
                        StaffWork.reference.ilike("%" + args.query + "%")
                    )
                for r in db.scalars(query.limit(100)):
                    target = (
                        db.get(Review, r.review_id)
                        if r.review_id
                        else db.get(FinanceCase, r.finance_id)
                    )
                    owner = db.get(Store, target.store_id)
                    assigned = db.get(User, r.assigned_id) if r.assigned_id else None
                    rows.append(
                        {
                            "reference": r.reference,
                            "kind": "moderation" if r.review_id else "financial review",
                            "store": owner.store_name,
                            "assigned_staff": (
                                assigned.first_name + " " + assigned.last_name
                            )
                            if assigned
                            else None,
                        }
                    )
            print(json.dumps(rows))
            return
        if not args.email:
            parser.error("--email is required for staff changes")
        email = args.email.strip().lower()
        user = db.scalar(select(AdminUser).where(AdminUser.email == email))
        if not user and args.action == "invite":
            password = args.password or getpass.getpass(f"Password for {email}: ")
            if len(password) < 10:
                parser.error("Admin password must be at least 10 characters")
            now = utcnow()
            user = AdminUser(
                marketplace_user_id=db.scalar(
                    select(User.id).where(User.email == email)
                ),
                email=email,
                first_name=args.first_name,
                last_name=args.last_name,
                role=args.role,
                password_hash=pwd_context.hash(password),
                is_active=True,
                created_at=now,
                updated_at=now,
            )
            db.add(user)
            db.flush()
        if not user:
            parser.error("Admin account unavailable")
        if args.action == "invite":
            access.invite(db, user.id, args.permission, args.operator_ref)
        elif args.action == "revoke":
            access.revoke(db, user.id, args.operator_ref)
        elif args.action == "reset-mfa":
            access.reset_mfa(db, user.id, args.operator_ref)
        elif args.action in {"permissions", "reinvite"}:
            access.permissions(
                db,
                user.id,
                args.permission,
                args.operator_ref,
                restore=args.action == "reinvite",
            )
        elif args.action == "audit":
            print(
                json.dumps(
                    [
                        {
                            "event": r.event,
                            "operator": r.operator_ref,
                            "at": r.occurred_at.isoformat(),
                        }
                        for r in db.scalars(
                            select(StaffAudit)
                            .where(StaffAudit.user_id == user.id)
                            .order_by(StaffAudit.occurred_at.desc())
                            .limit(50)
                        )
                    ]
                )
            )
            return
        elif args.action in {"assign-work", "unassign-work"}:
            work.assign(
                db,
                args.work_reference,
                user.id,
                args.operator_ref,
                remove=args.action == "unassign-work",
            )
        else:
            case = db.scalar(
                select(DisputeCase).where(DisputeCase.reference == args.case_reference)
            )
            if not case:
                parser.error("Dispute reference unavailable")
            (access.assign if args.action == "assign" else access.unassign)(
                db, user.id, case.id, args.operator_ref
            )
    print(
        "Staff access change committed with audit. No email or financial operation was sent."
    )


if __name__ == "__main__":
    main()
