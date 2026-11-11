"""Interrupt an owned cart write blocked by an explicitly observed PostgreSQL lock."""

import asyncio
import re
from uuid import UUID

import psycopg2


class LocalCartLock:
    def __init__(self, config, owner, email):
        if (
            config["DB_HOST"] not in {"127.0.0.1", "localhost", "::1"}
            or config["DB_NAME"] != "backend_verify"
        ):
            raise ValueError("Cart lock requires isolated loopback database")
        if not re.fullmatch(r"browser-buyer-[0-9a-f-]{36}@example.com", email):
            raise ValueError("Cart lock requires an owned synthetic buyer")
        self.config, self.owner, self.email = config, str(UUID(owner)), email
        self.connection = None

    def acquire(self):
        c = self.config
        self.connection = psycopg2.connect(
            host=c["DB_HOST"],
            port=int(c["DB_PORT"]),
            dbname=c["DB_NAME"],
            user=c["DB_USER"],
            password=c["DB_PASSWORD"],
            connect_timeout=2,
            options="-c statement_timeout=2000 -c lock_timeout=1000 -c idle_in_transaction_session_timeout=10000",
        )
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT c.owner_id FROM commerce_carts c JOIN users u ON u.id=c.owner_id WHERE c.owner_id=%s AND u.email=%s FOR UPDATE OF c",
                (self.owner, self.email),
            )
            assert cursor.fetchone(), "Owned synthetic cart not found"
            cursor.execute("SELECT pg_backend_pid()")
            self.pid = cursor.fetchone()[0]

    def blocked(self):
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE %s=ANY(pg_blocking_pids(pid)))",
                (self.pid,),
            )
            return cursor.fetchone()[0]

    def close(self):
        if self.connection:
            try:
                self.connection.rollback()
            finally:
                self.connection.close()


async def database_write_fault(client, token, selection, lock, proxy, report):
    report["passed"] = False
    before = await client.get("/api/v1/commerce/cart")
    assert before.status_code == 200
    before = before.json()
    items = [item for store in before["stores"] for item in store["items"]]
    assert len(items) == 1 and all(items[0][k] == v for k, v in selection.items())
    quantity = "1" if items[0]["quantity"] != "1" else "2"
    body = dict(selection, quantity=quantity, expected_revision=before["revision"])
    headers = {"X-CSRF-Token": token, "Origin": "http://127.0.0.1:3011"}
    pending = None
    try:
        await asyncio.to_thread(lock.acquire)
        pending = asyncio.create_task(
            client.put("/api/v1/commerce/cart/items", headers=headers, json=body)
        )
        for _ in range(50):
            if await asyncio.to_thread(lock.blocked):
                break
            assert not pending.done(), "Write finished before the lock was observed"
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("Owned write was not observed waiting for the lock")
        report["write_observed_waiting_for_lock"] = True
        proxy.cut()
        result = await asyncio.wait_for(pending, 6)
        report["interrupted_write_status"] = result.status_code
        assert result.status_code == 503
    finally:
        proxy.online = True
        await asyncio.to_thread(lock.close)
        if pending:
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
    statuses = []
    for _ in range(10):
        recovered = await client.get("/api/v1/commerce/cart")
        statuses.append(recovered.status_code)
        if recovered.status_code == 200:
            break
        await asyncio.sleep(0.2)
    report["recovery_attempts"] = statuses
    assert recovered.status_code == 200
    # Reconcile before retrying. Never assume a failed response means rollback.
    assert recovered.json() == before, (
        "Cart changed during interrupted request; do not retry blindly"
    )
    report["reconciled_unchanged"] = True
    retry = await client.put("/api/v1/commerce/cart/items", headers=headers, json=body)
    assert retry.status_code == 200
    saved = retry.json()
    assert saved["revision"] == before["revision"] + 1
    rows = [item for store in saved["stores"] for item in store["items"]]
    assert len(rows) == 1 and rows[0]["quantity"] == quantity
    assert all(rows[0][k] == v for k, v in selection.items())
    replay = await client.put("/api/v1/commerce/cart/items", headers=headers, json=body)
    assert replay.status_code == 200 and replay.json() == saved
    final = await client.get("/api/v1/commerce/cart")
    assert final.status_code == 200 and final.json() == saved
    report.update(
        passed=True, retry_revision_increment=1, identical_retry_unchanged=True
    )
    return report
