"""Run tests with explicit, isolated service targets. Does not create/drop databases."""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verification.isolation import isolated_environment

PAYLUK_LIFECYCLE = [
    "test_payluk_sandbox.py",
    "test_payluk_order_bindings.py",
    "test_payluk_sessions.py",
    "test_payluk_escrows.py",
    "test_payluk_capture_workflow.py",
    "test_payluk_application.py",
    "test_payluk_payment_races.py",
    "test_payluk_webhooks.py",
    "test_payluk_settlement_poll.py",
    "test_payluk_monitoring.py",
    "test_buyer_wallet_workflow.py",
    "test_refund_buyer_fee.py",
    "test_store_credit.py",
]


# Conservative per-file cost floors from hosted run 48945875246 (2026-12-12).
# Its top-20 phase summaries are incomplete; unprofiled files retain a nonzero
# estimate. CI emits all phase durations so these hints can be recalibrated.
SHARD_SECONDS = {
    "test_shipping_packing.py": 71,
    "test_courier_pickup.py": 67,
    "test_courier_cancellation.py": 56,
    "test_courier_collection.py": 49,
    "test_durable_payout_dispatch.py": 31,
    "test_paid_cancellations.py": 20,
    "test_carrier_delivery_receipt.py": 15,
    "test_support_access.py": 13,
    "test_queue_backpressure.py": 12,
    "test_reliability_mixed.py": 11,
    "test_admin_identity_migration.py": 10,
    "test_database_restore.py": 9,
    "test_order_fulfilment.py": 7,
    "test_fulfilment.py": 7,
    "test_order_notifications.py": 5,
    "test_admin_finance.py": 5,
}


def shard_cost(path):
    return SHARD_SECONDS.get(Path(path).name, 3)


def shard_targets(targets, index, count):
    """Whole files stay together; CI jobs use independent service instances."""
    if not 1 <= count <= 8 or not 0 <= index < count:
        raise ValueError("Shard count must be 1..8 and index must be in range")
    if count == 1:
        return targets
    files = sorted(
        {
            str(file)
            for target in targets
            for file in (
                (
                    p
                    for p in Path(target).rglob("*.py")
                    if p.name.startswith("test_") or p.name.endswith("_test.py")
                )
                if Path(target).is_dir()
                else [Path(target)]
            )
        }
    )
    if count > len(files):
        raise ValueError("More shards than test files")
    # Longest-processing-time first keeps known expensive fixtures on different
    # independent service instances. Filename tie breaks keep assignments stable.
    groups, loads = [[] for _ in range(count)], [0] * count
    for file in sorted(files, key=lambda name: (-shard_cost(name), name)):
        destination = min(range(count), key=lambda n: (loads[n], n))
        groups[destination].append(file)
        loads[destination] += shard_cost(file)
    return sorted(groups[index])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--integration", action="store_true")
    parser.add_argument("--broker", action="store_true")
    parser.add_argument("--suite", choices=("all", "payluk-lifecycle"), default="all")
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--shard-count", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.shard_count <= 8 or not 0 <= args.shard_index < args.shard_count:
        parser.error("--shard-count must be 1..8 and --shard-index must be in range")
    if args.suite == "payluk-lifecycle" and not args.integration:
        parser.error(
            "payluk-lifecycle requires --integration and isolated test services"
        )
    env = dict(os.environ)
    env.update(isolated_environment(env))
    env["MARTSPLAZA_INTEGRATION_TESTS"] = (
        "1" if args.integration or args.broker else "0"
    )
    env["MARTSPLAZA_BROKER_TESTS"] = "1" if args.broker else "0"
    suffix = uuid4().hex
    env.update(
        TASK_QUEUE="verify.tasks." + suffix,
        DEAD_LETTER_QUEUE="verify.dead." + suffix,
        TASK_EXCHANGE="verify.tasks",
        DEAD_LETTER_EXCHANGE="verify.dead",
    )
    if args.broker and not env.get("BROKER_URL"):
        raise RuntimeError("--broker requires an isolated TEST_BROKER_URL")
    targets = (
        [str(ROOT / "verification" / name) for name in PAYLUK_LIFECYCLE]
        if args.suite == "payluk-lifecycle"
        else ["verification"]
    )
    targets = shard_targets(targets, args.shard_index, args.shard_count)
    print(
        f"Verification shard {args.shard_index + 1}/{args.shard_count}: {len(targets)} targets",
        flush=True,
    )
    return subprocess.call(
        [
            sys.executable,
            "-m",
            "pytest",
            *targets,
            "-q",
            "--tb=short",
            "--durations=0",
        ],
        cwd=ROOT,
        env=env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
