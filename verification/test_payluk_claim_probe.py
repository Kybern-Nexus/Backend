"""Claim diagnostics use synthetic HTTP and a real durable SQLite journal."""

import hashlib
import hmac
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from api.infrastructure.payluk import PaylukConfig, StagingConfig
from api.infrastructure.payluk_claim_probe import (
    ClaimProbe,
    ProbeStopped,
    private_journal,
    provider_time,
)


class ClaimExperimentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "probe.sqlite3"
        self.db = private_journal(self.path)
        self.config = StagingConfig(
            "sk_test_synthetic_claim", "pk_test_synthetic_claim"
        )
        self.time = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)
        self.calls = []
        self.claim_mode = "reject"
        self.credits = []
        self.escrow = None
        self.probe = self.open_probe()
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(self.db.close)
        self.addCleanup(self.probe.close)

    def pause(self, seconds):
        self.time += timedelta(seconds=seconds)

    def open_probe(self):
        return ClaimProbe(
            self.config,
            self.db,
            transport=httpx.MockTransport(self.handle),
            clock=lambda: self.time,
            pause=self.pause,
        )

    def handle(self, request):
        self.calls.append((request.method, request.url.path))
        self.assertEqual(request.url.host, "staging.api.payluk.ng")
        path = request.url.path
        data = {}
        if path == "/v1/customer/create":
            data = json.loads(request.content)
            data["customerId"] = ("a" if "seller" in data["email"] else "b") * 24
        elif path == "/v1/escrow/create":
            self.escrow = {
                "id": "c" * 24,
                "paymentToken": "PY_synthetic_claim_probe",
                "purpose": "MartsPlaza claim probe " + self.probe.run,
                "sellerId": "a" * 24,
                "buyerId": None,
                "isSeller": True,
                "amount": 1000,
                "fee": 20,
                "additionalFee": 0,
                "whoPays": "seller",
                "maxDelivery": 1,
                "deliveryTimeline": "minutes",
                "state": "AWAITING_PAYMENT",
                "status": "PENDING",
            }
            data = self.escrow
        elif path == "/v1/payment/escrow":
            self.escrow.update(
                buyerId="b" * 24,
                state="OPENED",
                status="ONGOING",
                paidAt=self.time.isoformat(),
            )
        elif path.startswith("/v1/escrow/verify/"):
            data = self.escrow
        elif path == "/v1/payment/history":
            data = {"data": self.credits}
        elif path == "/v1/wallet":
            data = {"currency": "NG", "mainBalance": 0, "escrowBalance": 980}
        elif path.startswith("/v1/escrow/claim-funds/"):
            if self.claim_mode == "rate_limit":
                return httpx.Response(
                    429,
                    headers={"Retry-After": "90"},
                    json={"status": 429, "message": "Too many request", "data": {}},
                )
            if self.claim_mode == "timeout":
                raise httpx.ReadTimeout("Synthetic private upstream message")
            if self.claim_mode == "reject":
                return httpx.Response(
                    400,
                    json={
                        "status": 400,
                        "message": "Escrow cannot be claimed yet",
                        "data": {},
                    },
                )
            if self.claim_mode == "pending":
                self.escrow.update(state="OPENED", status="CLAIMED")
                return httpx.Response(
                    200,
                    json={
                        "status": 200,
                        "message": "Funds claimed successfully",
                        "data": self.escrow,
                    },
                )
            self.escrow.update(
                state="CLOSED", status="CLAIMED", completedAt=self.time.isoformat()
            )
            self.credits = [
                {
                    "amount": 980,
                    "status": "success",
                    "transactionType": "escrow",
                    "creditType": "credit",
                    "escrowDetails": {"paymentToken": self.escrow["paymentToken"]},
                }
            ]
        return httpx.Response(200, json={"status": 200, "data": data})

    def claim_calls(self):
        return sum("claim-funds" in p for _, p in self.calls)

    def test_rejects_live_or_non_staging_config_without_network(self):
        for config in [
            PaylukConfig("sk_live_synthetic", "pk_live_synthetic"),
            PaylukConfig("sk_test_synthetic", "pk_test_synthetic"),
        ]:
            with self.assertRaises(ValueError):
                ClaimProbe(config, self.db)

    def test_restart_reuses_fixture_writes_and_exports_no_profiles_keys_or_tokens(self):
        self.probe.prepare()
        mutations = [c for c in self.calls if c[0] != "GET"]
        self.probe.close()
        self.probe = self.open_probe()
        self.probe.prepare()
        self.assertEqual(mutations, [c for c in self.calls if c[0] != "GET"])
        report = json.dumps(self.probe.report())
        for private in [
            "example.invalid",
            self.config.secret_key,
            self.config.public_key,
            "a" * 24,
            "PY_synthetic_claim_probe",
        ]:
            self.assertNotIn(private, report)

    def test_early_rejection_is_evidence_but_never_a_claim_retry(self):
        self.probe.prepare()
        result = self.probe.claim("early")
        self.assertEqual(self.claim_calls(), 1)
        self.assertEqual(
            next(a for a in result["actions"] if a["action"] == "claim_early")[
                "reason"
            ],
            "not_yet_eligible",
        )
        self.probe.claim("early")
        self.assertEqual(self.claim_calls(), 1)
        self.assertEqual(self.escrow["state"], "OPENED")

    def test_timeout_is_fenced_and_read_only_after_restart(self):
        self.probe.prepare()
        self.claim_mode = "timeout"
        self.probe.claim("early")
        self.probe.close()
        self.probe = self.open_probe()
        self.probe.claim("early")
        self.assertEqual(self.claim_calls(), 1)
        self.assertNotIn(
            "Synthetic private upstream message", json.dumps(self.probe.report())
        )

    def test_eligible_phase_requires_actual_elapsed_time(self):
        self.probe.prepare()
        with self.assertRaisesRegex(ProbeStopped, "wrong_phase"):
            self.probe.claim("eligible")
        self.assertEqual(self.claim_calls(), 0)
        self.time += timedelta(days=1, minutes=2)
        self.claim_mode = "close"
        result = self.probe.claim("eligible")
        history = [o for o in result["observations"] if o["kind"] == "seller_history"][
            -1
        ]
        self.assertEqual(
            history["matching_seller_credits"],
            [{"amount_minor": 98000, "status": "success"}],
        )
        self.assertEqual(self.escrow["state"], "CLOSED")

    def test_early_acknowledgement_prevents_a_second_financial_claim_phase(self):
        self.probe.prepare()
        # Simulate acceptance that starts a pending window rather than closes escrow.
        original = self.probe._send

        def pending(method, path, **kwargs):
            if "claim-funds" in path:
                return 200, {
                    "status": 200,
                    "data": {"state": "OPENED", "status": "ONGOING"},
                }
            return original(method, path, **kwargs)

        self.probe._send = pending
        self.probe.claim("early")
        self.time += timedelta(days=2)
        with self.assertRaisesRegex(ProbeStopped, "observe_only"):
            self.probe.claim("eligible")

    def test_changed_binding_and_dispute_prevent_claim(self):
        self.probe.prepare()
        self.escrow["status"] = "DISPUTED"
        with self.assertRaisesRegex(ProbeStopped, "undisputed"):
            self.probe.claim("early")
        self.escrow["sellerId"] = "d" * 24
        with self.assertRaisesRegex(ProbeStopped, "binding_mismatch"):
            self.probe.claim("early")
        self.assertEqual(self.claim_calls(), 0)

    def test_role_scoped_verify_may_omit_party_ids_but_must_confirm_seller(self):
        self.probe.prepare()
        self.escrow.pop("sellerId")
        self.escrow.pop("buyerId")
        self.probe.claim("early")
        self.assertEqual(self.claim_calls(), 1)
        self.escrow["isSeller"] = False
        with self.assertRaisesRegex(ProbeStopped, "binding_mismatch"):
            self.probe.claim("early")

    def test_webhook_authentication_scope_deduplication_and_truthful_provenance(self):
        self.probe.prepare()
        raw = json.dumps(
            {
                "event": "escrow.disputed",
                "data": {**self.escrow, "environment": "test", "merchantId": 42},
            }
        ).encode()
        sig = hmac.new(self.config.secret_key.encode(), raw, hashlib.sha512).hexdigest()
        with self.assertRaises(ValueError):
            self.probe.ingest_webhook(raw, "0" * 128)
        self.probe.ingest_webhook(raw, sig)
        self.probe.ingest_webhook(raw, sig)
        result = self.probe.report()
        self.assertEqual(len(result["signature_validated_imports"]), 1)
        self.assertFalse(result["provider_webhook_delivery_proven"])

    def test_scope_change_and_world_readable_journal_rejected(self):
        other = StagingConfig("sk_test_other", "pk_test_other")
        with self.assertRaises(ValueError):
            ClaimProbe(other, self.db)
        self.path.chmod(0o644)
        with self.assertRaises(ValueError):
            private_journal(self.path)

    def test_rate_limited_claim_stops_without_immediate_read_requests(self):
        self.probe.prepare()
        self.claim_mode = "rate_limit"
        before = len(self.calls)
        self.probe.claim("early")
        self.assertEqual(len(self.calls) - before, 2)  # scoped pre-read, one claim
        self.assertEqual(self.claim_calls(), 1)
        next_at = float(
            self.db.execute(
                "SELECT value FROM meta WHERE name='next_request'"
            ).fetchone()[0]
        )
        self.assertGreaterEqual(next_at, self.time.timestamp() + 90)

    def test_process_death_fence_prevents_a_claim_from_being_sent(self):
        self.probe.prepare()
        path = "/v1/escrow/claim-funds/" + self.escrow["paymentToken"]
        from api.infrastructure.payluk_json import canonical

        digest = hashlib.sha256(
            canonical(["GET", path, {"customer": "a" * 24}]).encode()
        ).hexdigest()
        with self.db:
            self.db.execute(
                "INSERT INTO actions(name,digest,state,started_at) VALUES(?,?,'submitting',?)",
                ("claim_early", digest, self.time.isoformat()),
            )
        self.probe.claim("early")
        self.assertEqual(self.claim_calls(), 0)

    def test_unix_and_iso_paid_timestamps_have_identical_eligibility(self):
        expected = datetime(2026, 12, 10, 10, 23, 42, tzinfo=timezone.utc)
        for value in [1796898222, "1796898222", "2026-12-10T10:23:42Z"]:
            self.assertEqual(provider_time(value), expected)
        for value in [True, "2026-12-10T10:23:42", "tomorrow", 10**30]:
            with self.assertRaises(ValueError):
                provider_time(value)

    def test_primary_claim_fixture_cannot_be_disputed_by_accident(self):
        self.probe.prepare()
        with self.assertRaisesRegex(ProbeStopped, "separate_control"):
            self.probe.dispute()

    def test_ng_wallet_currency_reports_available_and_held_balances(self):
        result = self.probe.prepare()
        wallet = [o for o in result["observations"] if o["kind"] == "seller_wallet"][-1]
        self.assertEqual(wallet["main_balance_minor"], 0)
        self.assertEqual(wallet["escrow_balance_minor"], 98000)

    def test_acknowledged_open_claimed_state_does_not_imply_cash_release(self):
        self.probe.prepare()
        self.time += timedelta(days=2)
        self.claim_mode = "pending"
        result = self.probe.claim("eligible")
        state = [o for o in result["observations"] if o["kind"] == "escrow"][-1]
        history = [o for o in result["observations"] if o["kind"] == "seller_history"][
            -1
        ]
        self.assertEqual((state["state"], state["status"]), ("OPENED", "CLAIMED"))
        self.assertIsNone(state["completed_at"])
        self.assertEqual(history["matching_seller_credits"], [])
        self.assertFalse(result["application_financial_authority"])
        with self.assertRaises(ProbeStopped):
            self.probe.claim("eligible")
        self.assertEqual(self.claim_calls(), 1)

    def test_concurrent_process_style_clients_dispatch_only_one_claim(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        entered, release = Event(), Event()
        calls = []

        def handler(request):
            calls.append(request.url.path)
            entered.set()
            if not release.wait(3):
                raise AssertionError("Owned test request was not released")
            return httpx.Response(200, json={"status": 200, "data": {}})

        def attempt():
            db = private_journal(self.path)
            probe = ClaimProbe(
                self.config,
                db,
                transport=httpx.MockTransport(handler),
                pause=lambda _: None,
            )
            try:
                return probe.once(
                    "concurrent_claim",
                    "GET",
                    "/v1/escrow/claim-funds/PY_synthetic_concurrent",
                )
            finally:
                probe.close()
                db.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(attempt)
            try:
                self.assertTrue(entered.wait(2))
                second = executor.submit(attempt)
                with self.assertRaisesRegex(ProbeStopped, "already_attempted"):
                    second.result(timeout=2)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=2), {})
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
