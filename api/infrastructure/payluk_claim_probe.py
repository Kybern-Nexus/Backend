"""Sandbox-only claim experiment. No application database or financial authority.

All mutations, including Payluk's GET claim, are fenced before dispatch. Journals
contain private synthetic provider records; only allowlisted summaries leave them.
"""

import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx

from api.infrastructure.payluk import StagingConfig
from api.infrastructure.payluk_api import (
    identifier,
    invalid_constant,
    minor_units,
    payment_token,
    unique_object,
)
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_webhooks import discover_staging_notification

ORIGIN = "https://staging.api.payluk.ng"
STATES = {"AWAITING_PAYMENT", "OPENED", "CLOSED"}
STATUSES = {
    "PENDING",
    "ONGOING",
    "COMPLETED",
    "CLAIMED",
    "DISPUTED",
    "INVESTIGATING",
    "REFUNDED",
    "SPLIT",
}


class ProbeStopped(RuntimeError):
    """Fixed diagnostic code only; never a provider exception body."""


def now():
    return datetime.now(timezone.utc)


def provider_time(value):
    """Observed Payluk paidAt uses Unix seconds; ISO timestamps also occur."""
    if type(value) is int or (
        isinstance(value, str) and re.fullmatch(r"[0-9]{9,10}", value)
    ):
        if not 946684800 <= int(value) <= 4133980800:
            raise ValueError("Invalid provider timestamp")
        result = datetime.fromtimestamp(int(value), timezone.utc)
    elif isinstance(value, str):
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("Invalid provider timestamp")
    if result.tzinfo is None or not 2000 <= result.year <= 2100:
        raise ValueError("Invalid provider timestamp")
    return result.astimezone(timezone.utc)


def private_journal(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise ValueError("Journal must be a private regular file")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        if os.fstat(fd).st_mode & 0o077:
            raise ValueError("Journal must have mode 600")
    finally:
        os.close(fd)
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA journal_mode=DELETE")
    db.executescript("""
      CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS actions(name TEXT PRIMARY KEY,digest TEXT NOT NULL,
        state TEXT NOT NULL,started_at TEXT NOT NULL,finished_at TEXT,http_status INTEGER,payload TEXT);
      CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,
        observed_at TEXT NOT NULL,http_status INTEGER,payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS webhooks(digest TEXT PRIMARY KEY,received_at TEXT NOT NULL,payload TEXT NOT NULL);
    """)
    return db


class ClaimProbe:
    def __init__(
        self,
        config,
        db,
        *,
        transport=None,
        pause=time.sleep,
        clock=now,
        interval=7,
        scenario="claim",
    ):
        if (
            not isinstance(config, StagingConfig)
            or config.environment != "test"
            or config.base_url.rstrip("/") != ORIGIN
        ):
            raise ValueError(
                "Claim experiments require Payluk staging test credentials"
            )
        if scenario not in {"claim", "dispute"}:
            raise ValueError("Invalid scenario")
        self.db, self.clock, self.pause, self.interval = db, clock, pause, interval
        self.config = config
        self.key = config.secret_key
        scope = hashlib.sha256((ORIGIN + "\0" + self.key).encode()).hexdigest()
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM meta WHERE name='scope'").fetchone()
            if row and row[0] != scope:
                raise ValueError("Journal credential scope changed")
            db.execute("INSERT OR IGNORE INTO meta VALUES('scope',?)", (scope,))
            db.execute("INSERT OR IGNORE INTO meta VALUES('run',?)", (uuid4().hex,))
            db.execute("INSERT OR IGNORE INTO meta VALUES('scenario',?)", (scenario,))
            if (
                db.execute("SELECT value FROM meta WHERE name='scenario'").fetchone()[0]
                != scenario
            ):
                raise ValueError("Journal scenario changed")
        self.run = db.execute("SELECT value FROM meta WHERE name='run'").fetchone()[0]
        self.scenario = scenario
        self.client = httpx.Client(
            base_url=ORIGIN,
            headers={"Authorization": "Bearer " + self.key},
            timeout=httpx.Timeout(20, connect=5),
            follow_redirects=False,
            transport=transport,
        )

    def close(self):
        self.client.close()

    def _send(self, method, path, *, customer=None, body=None, form=None):
        # Serialize reservations across processes sharing this journal. A 429 from
        # other uses of this merchant key is retained, never automatically retried.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute(
                "SELECT value FROM meta WHERE name='next_request'"
            ).fetchone()
            target = max(self.clock().timestamp(), float(row[0]) if row else 0)
            self.db.execute(
                "INSERT OR REPLACE INTO meta VALUES('next_request',?)",
                (str(target + self.interval),),
            )
        self.pause(max(0, target - self.clock().timestamp()))
        headers = {"customer-id": identifier(customer)} if customer else {}
        kwargs = {"json": body} if body is not None else {}
        if form is not None:
            kwargs = {"files": {k: (None, str(v)) for k, v in form.items()}}
        try:
            with self.client.stream(method, path, headers=headers, **kwargs) as r:
                raw = bytearray()
                for chunk in r.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 262144:
                        return None, {"error": "oversized_response"}
                try:
                    payload = json.loads(
                        raw,
                        parse_float=Decimal,
                        parse_constant=invalid_constant,
                        object_pairs_hook=unique_object,
                    )
                except (ValueError, RecursionError):
                    return r.status_code, {"error": "invalid_response"}
                if not isinstance(payload, dict):
                    return r.status_code, {"error": "invalid_response"}
                if r.status_code == 429:
                    try:
                        retry = min(
                            3600, max(60, int(r.headers.get("retry-after", "60")))
                        )
                    except ValueError:
                        retry = 60
                    with self.db:
                        self.db.execute(
                            "UPDATE meta SET value=? WHERE name='next_request'",
                            (str(self.clock().timestamp() + retry),),
                        )
                return r.status_code, payload
        except httpx.HTTPError:
            return None, {"error": "transport_unknown"}

    def once(self, name, method, path, **kwargs):
        digest = hashlib.sha256(canonical([method, path, kwargs]).encode()).hexdigest()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute(
                "SELECT digest,state,payload FROM actions WHERE name=?", (name,)
            ).fetchone()
            if row:
                if row[0] != digest or row[1] != "acknowledged":
                    raise ProbeStopped("action_already_attempted_reconcile_only")
                return json.loads(row[2], parse_float=Decimal)["data"]
            self.db.execute(
                "INSERT INTO actions(name,digest,state,started_at) VALUES(?,?,'submitting',?)",
                (name, digest, self.clock().isoformat()),
            )
        code, payload = self._send(method, path, **kwargs)
        accepted = (
            code in {200, 201}
            and type(payload.get("status")) is int
            and payload["status"] in {200, 201}
            and isinstance(payload.get("data"), dict)
        )
        with self.db:
            self.db.execute(
                "UPDATE actions SET state=?,finished_at=?,http_status=?,payload=? WHERE name=?",
                (
                    "acknowledged" if accepted else "review",
                    self.clock().isoformat(),
                    code,
                    canonical(payload),
                    name,
                ),
            )
        if not accepted:
            raise ProbeStopped("provider_rejected_or_ambiguous_no_retry")
        return payload["data"]

    def read(self, kind, path, *, customer=None):
        code, payload = self._send("GET", path, customer=customer)
        with self.db:
            self.db.execute(
                "INSERT INTO observations(kind,observed_at,http_status,payload) VALUES(?,?,?,?)",
                (kind, self.clock().isoformat(), code, canonical(payload)),
            )
        if (
            code != 200
            or type(payload.get("status")) is not int
            or payload["status"] != 200
            or "data" not in payload
        ):
            raise ProbeStopped("read_unavailable")
        return payload["data"]

    def fixture(self, name):
        row = self.db.execute(
            "SELECT payload FROM actions WHERE name=? AND state='acknowledged'", (name,)
        ).fetchone()
        if not row:
            raise ProbeStopped("prepare_required")
        return json.loads(row[0], parse_float=Decimal)["data"]

    def customers(self):
        return tuple(
            identifier(self.fixture(role)["customerId"]) for role in ("seller", "buyer")
        )

    def bound_escrow(self, data):
        created = self.fixture("escrow")
        seller, buyer = self.customers()
        if not isinstance(data, dict) or any(
            [
                data.get("id") != created["id"],
                data.get("paymentToken") != created["paymentToken"],
                data.get("purpose") != "MartsPlaza claim probe " + self.run,
                data.get("isSeller") is not True,
                data.get("sellerId") not in (None, seller),
                data.get("buyerId") not in (None, buyer),
                minor_units(data.get("amount")) != 100000,
                data.get("whoPays") != "seller",
                data.get("maxDelivery") != 1,
                data.get("deliveryTimeline") != "minutes",
            ]
        ):
            raise ProbeStopped("synthetic_escrow_binding_mismatch")
        return data

    def prepare(self):
        for role in ("seller", "buyer"):
            suffix = (
                int(hashlib.sha256((self.run + role).encode()).hexdigest(), 16)
                % 1000000
            )
            profile = {
                "firstname": "MartsPlaza",
                "lastname": "Probe" + role.title(),
                "email": "marts-claim-" + self.run + "-" + role + "@example.invalid",
                "phone": f"0800{suffix:06d}{0 if role == 'buyer' else 1}",
                "countryId": "NG",
            }
            customer = self.once(role, "POST", "/v1/customer/create", body=profile)
            if customer.get("email") != profile["email"]:
                raise ProbeStopped("synthetic_customer_binding_mismatch")
            cid = identifier(customer.get("customerId"))
            self.once(
                role + "_permissions",
                "PUT",
                "/v1/customer/permissions/" + cid,
                body={
                    "canBuy": role == "buyer",
                    "canSell": role == "seller",
                    "canWithdraw": False,
                },
            )
        seller, buyer = self.customers()
        self.once(
            "topup", "POST", "/v1/payment/topup", customer=buyer, body={"amount": 5000}
        )
        created = self.once(
            "escrow",
            "POST",
            "/v1/escrow/create",
            customer=seller,
            form={
                "amount": 1000,
                "purpose": "MartsPlaza claim probe " + self.run,
                "whoPays": "seller",
                "maxDelivery": 1,
                "deliveryTimeline": "minutes",
                "totalQuantity": 1,
            },
        )
        token = payment_token(created.get("paymentToken"))
        escrow = self.bound_escrow(
            self.read("before_funding", "/v1/escrow/verify/" + token, customer=seller)
        )
        if (
            self.db.execute("SELECT 1 FROM actions WHERE name='fund'").fetchone()
            is None
        ):
            if (
                escrow.get("state") != "AWAITING_PAYMENT"
                or minor_units(escrow.get("additionalFee", 0)) != 0
            ):
                raise ProbeStopped("unexpected_funding_terms")
        self.once(
            "fund",
            "POST",
            "/v1/payment/escrow",
            customer=buyer,
            body={
                "amount": 1000,
                "reference": "mp-claim-" + self.run,
                "transactionType": "escrow",
                "gateway": "wallet",
                "escrowDetails": {"escrowId": identifier(created.get("id"))},
            },
        )
        return self.observe()

    def observe(self):
        seller, _ = self.customers()
        token = payment_token(self.fixture("escrow")["paymentToken"])
        self.bound_escrow(
            self.read("escrow", "/v1/escrow/verify/" + token, customer=seller)
        )
        self.read("seller_wallet", "/v1/wallet", customer=seller)
        self.read(
            "seller_history",
            "/v1/payment/history?type=escrow&limit=100&page=1",
            customer=seller,
        )
        return self.report()

    def claim(self, phase):
        if phase not in {"early", "eligible"}:
            raise ValueError("Invalid claim phase")
        if self.scenario != "claim":
            raise ProbeStopped("claim_requires_claim_scenario")
        if (
            phase == "eligible"
            and self.db.execute(
                "SELECT 1 FROM actions WHERE name='claim_early' AND state='acknowledged'"
            ).fetchone()
        ):
            raise ProbeStopped("early_claim_acknowledged_observe_only")
        seller, buyer = self.customers()
        token = payment_token(self.fixture("escrow")["paymentToken"])
        escrow = self.bound_escrow(
            self.read(
                "before_claim_" + phase, "/v1/escrow/verify/" + token, customer=seller
            )
        )
        funded = self.db.execute(
            "SELECT 1 FROM actions WHERE name='fund' AND state='acknowledged'"
        ).fetchone()
        if (
            not funded
            or escrow.get("state") != "OPENED"
            or escrow.get("status") != "ONGOING"
            or escrow.get("buyerId") not in (None, buyer)
        ):
            raise ProbeStopped("claim_requires_open_undisputed_synthetic_escrow")
        paid = provider_time(escrow["paidAt"])
        documented = paid + timedelta(days=1, minutes=1)
        if (phase == "early") != (self.clock() < documented):
            raise ProbeStopped("wrong_phase_for_documented_eligibility")
        try:
            self.once(
                "claim_" + phase,
                "GET",
                "/v1/escrow/claim-funds/" + token,
                customer=seller,
            )
        except ProbeStopped:
            # A rejection/timeout is itself evidence. Reads are safe; no claim retry.
            limited = self.db.execute(
                "SELECT 1 FROM actions WHERE name=? AND http_status=429",
                ("claim_" + phase,),
            ).fetchone()
            return self.report() if limited else self.observe()
        return self.observe()

    def dispute(self):
        if self.scenario != "dispute":
            raise ProbeStopped("dispute_requires_separate_control_journal")
        seller, buyer = self.customers()
        token = payment_token(self.fixture("escrow")["paymentToken"])
        escrow = self.bound_escrow(
            self.read("before_dispute", "/v1/escrow/verify/" + token, customer=seller)
        )
        if escrow.get("state") != "OPENED" or escrow.get("status") != "ONGOING":
            raise ProbeStopped("dispute_requires_open_synthetic_escrow")
        self.once(
            "dispute",
            "POST",
            "/v1/escrow/submit-dispute/" + token,
            customer=buyer,
            form={
                "message": "Synthetic MartsPlaza sandbox claim/dispute control; not a customer complaint."
            },
        )
        return self.observe()

    def ingest_webhook(self, raw, signature):
        notice = discover_staging_notification(self.config, raw, signature)
        expected_merchant = self.fixture("escrow").get("merchantId")
        if (
            expected_merchant is not None
            and notice.data.get("merchantId") != expected_merchant
        ):
            raise ValueError("Unrelated webhook")
        payload = json.loads(
            raw,
            parse_float=Decimal,
            parse_constant=invalid_constant,
            object_pairs_hook=unique_object,
        )
        if not isinstance(payload, dict) or payload.get("event") not in {
            "escrow.ongoing",
            "escrow.claimed",
            "escrow.disputed",
            "escrow.completed",
        }:
            raise ValueError("Unrelated webhook")
        self.bound_escrow(payload.get("data"))
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO webhooks VALUES(?,?,?)",
                (
                    hashlib.sha256(raw).hexdigest(),
                    self.clock().isoformat(),
                    canonical(payload),
                ),
            )

    def report(self):
        observations = []
        token = None
        row = self.db.execute(
            "SELECT payload FROM actions WHERE name='escrow' AND state='acknowledged'"
        ).fetchone()
        if row:
            token = json.loads(row[0])["data"]["paymentToken"]
        for kind, at, code, raw in self.db.execute(
            "SELECT kind,observed_at,http_status,payload FROM observations ORDER BY id"
        ):
            payload = json.loads(raw, parse_float=Decimal)
            data = payload.get("data", {})
            result = {"kind": kind, "observed_at": at, "http_status": code}
            if kind in {
                "escrow",
                "before_funding",
                "before_claim_early",
                "before_claim_eligible",
                "before_dispute",
            } and isinstance(data, dict):
                result.update(
                    {
                        "state": data.get("state")
                        if data.get("state") in STATES
                        else None,
                        "status": data.get("status")
                        if data.get("status") in STATUSES
                        else None,
                        "paid_at": data.get("paidAt"),
                        "completed_at": data.get("completedAt"),
                    }
                )
                if data.get("paidAt"):
                    try:
                        result["paid_at"] = provider_time(data["paidAt"]).isoformat()
                        result["documented_eligible_at"] = (
                            provider_time(data["paidAt"]) + timedelta(days=1, minutes=1)
                        ).isoformat()
                    except (ValueError, TypeError):
                        result["paid_at"] = None
                        result["provider_timestamp_valid"] = False
            if (
                kind == "seller_wallet"
                and isinstance(data, dict)
                and data.get("currency") in {"NG", "NGN"}
            ):
                for source, label in (
                    ("mainBalance", "main_balance_minor"),
                    ("escrowBalance", "escrow_balance_minor"),
                ):
                    if source in data:
                        result[label] = minor_units(data[source])
            if kind == "seller_history":
                items = data.get("data", []) if isinstance(data, dict) else data
                result["matching_seller_credits"] = (
                    [
                        {
                            "amount_minor": minor_units(x["amount"]),
                            "status": x.get("status")
                            if x.get("status")
                            in {"success", "pending", "failed", "reversed"}
                            else None,
                        }
                        for x in items
                        if isinstance(items, list)
                        and isinstance(x, dict)
                        and x.get("creditType") == "credit"
                        and x.get("transactionType") == "escrow"
                        and isinstance(x.get("escrowDetails"), dict)
                        and x["escrowDetails"].get("paymentToken") == token
                    ]
                    if isinstance(items, list)
                    else []
                )
            observations.append(result)
        actions = []
        for name, state, at, finished, code, raw in self.db.execute(
            "SELECT name,state,started_at,finished_at,http_status,payload FROM actions ORDER BY started_at"
        ):
            payload = json.loads(raw) if raw else {}
            reason = (
                "not_yet_eligible"
                if payload.get("message") == "Escrow cannot be claimed yet"
                else None
            )
            action = {
                "action": name,
                "state": state,
                "started_at": at,
                "finished_at": finished,
                "http_status": code,
                "reason": reason,
            }
            if name.startswith("claim_") and isinstance(payload.get("data"), dict):
                data = payload["data"]
                action["response_fields"] = sorted(
                    k for k in data if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,60}", k)
                )
                action["response_state"] = (
                    data.get("state") if data.get("state") in STATES else None
                )
                action["response_status"] = (
                    data.get("status") if data.get("status") in STATUSES else None
                )
            actions.append(action)
        hooks = []
        for at, raw in self.db.execute(
            "SELECT received_at,payload FROM webhooks ORDER BY received_at"
        ):
            p = json.loads(raw)
            hooks.append(
                {
                    "event": p["event"],
                    "imported_at": at,
                    "state": p["data"].get("state")
                    if p["data"].get("state") in STATES
                    else None,
                }
            )
        return {
            "environment": "test",
            "scenario": self.scenario,
            "escrow_correlation_digest": hashlib.sha256(token.encode()).hexdigest()
            if token
            else None,
            "application_financial_authority": False,
            "actions": actions,
            "observations": observations,
            "signature_validated_imports": hooks,
            "provider_webhook_delivery_proven": False,
        }
