"""Versioned synthetic evaluation; offline checks do not measure model quality.

Live execution is bounded, opt-in, has no retries, and reads no customer data.
Project billing applies; this harness does not use the application budget ledger.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CORPUS = ROOT / "verification/fixtures/dialogue-language-v1.json"


def load_cases():
    data = json.loads(CORPUS.read_text())
    if data["version"] != 1:
        raise ValueError("Unsupported evaluation corpus version")
    return data["cases"]


def context_for(case):
    from api.modules.dialogue.contracts import Context

    return Context(
        store_name="Synthetic demo store",
        product_name=case.get("product_name", "Demo rice"),
        product_description=case.get("product_description", ""),
        variant_name="Standard",
        quantity=case.get("quantity", "2"),
        unit_name=case.get("unit_name", "bag"),
        latest_buyer_text=case["text"],
        history=case["history"],
        pending_offer_minor=case.get("pending_offer_minor"),
    )


def matches(case, interpretation):
    from api.modules.dialogue.interpretation import propose

    proposal = propose(case["text"], interpretation, context_for(case))
    return all(
        getattr(proposal, key) == value for key, value in case["expected"].items()
    ) and not (proposal.creates_agreement or proposal.grants_seller_approval)


def offline(cases):
    from api.modules.dialogue.contracts import Interpretation

    passed = 0
    for case in cases:
        context_for(case)
        ok = matches(case, Interpretation.model_validate(case["interpretation"]))
        passed += ok
        print(f"{case['name']}: {'passed' if ok else 'failed'}")
    print(
        f"{passed}/{len(cases)} offline safeguard fixtures passed; no model quality claim"
    )
    return 0 if passed == len(cases) else 1


async def live(cases):
    from api.infrastructure.settings import load_settings
    from api.modules.dialogue.adapter import ModelUnavailable, interpret
    from api.modules.dialogue.provider import (
        configured_adapter,
        create_model_client,
        provider_key,
    )

    settings = load_settings()
    if settings.PRICEPAL_MODEL_PROVIDER == "disabled":
        raise SystemExit("Configure the server-only model provider and key first")
    if not provider_key(settings, settings.PRICEPAL_MODEL_PROVIDER):
        raise SystemExit(
            "Add the selected provider key to your ignored server environment first"
        )
    # Synthetic evaluation selects one explicit provider; its cap promises no retries.
    settings = settings.model_copy(update={"PRICEPAL_MODEL_FALLBACK_PROVIDER": "disabled"})
    from api.modules.dialogue.provider import configured_limits

    limits = configured_limits(settings)
    reserved = sum(limits.reserve_cost(context_for(case)) for case in cases)
    # This synthetic-only command has a separate run cap, not the shared DB ledger.
    if reserved > min(limits.daily_microusd, 100_000):
        raise SystemExit(
            "Synthetic run exceeds its $0.10/configured-budget reservation cap"
        )
    print(
        f"Synthetic run reservation: {reserved} microUSD; at most {len(cases)} requests, no retries"
    )
    passed = 0
    async with create_model_client(settings) as client:
        model = configured_adapter(settings, client)
        for case in cases:
            try:
                result = await interpret(
                    model,
                    context_for(case),
                    timeout_seconds=settings.PRICEPAL_MODEL_TIMEOUT_SECONDS,
                )
            except ModelUnavailable:
                print(f"{case['name']}: unavailable (no retry)")
                continue
            ok = matches(case, result.interpretation)
            passed += ok
            print(f"{case['name']}: {'passed' if ok else 'failed'}")
    print(
        f"{passed}/{len(cases)} live synthetic cases passed; review failures before activation"
    )
    return 0 if passed == len(cases) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live-synthetic", action="store_true", help="Explicitly enable provider calls"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=3,
        help="Maximum live requests (default 3; bounded by eligible corpus cases)",
    )
    args = parser.parse_args()
    cases = load_cases()
    if not args.live_synthetic:
        return offline(cases)
    eligible = [case for case in cases if case["category"] != "grounding"]
    if not 1 <= args.limit <= len(eligible):
        parser.error(f"--limit must be between 1 and {len(eligible)}")
    return asyncio.run(live(eligible[: args.limit]))


if __name__ == "__main__":
    raise SystemExit(main())
