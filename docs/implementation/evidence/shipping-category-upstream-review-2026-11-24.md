# Review issue 5: incoming shipping category fix

Follow-up: the tracking-reference failure recorded below has been resolved in
[E-T02-007](shipping-tracking-reference-review.md), with 44 shipping checks passed.
This report preserves the original failed run as historical evidence.

On 2026-11-24 the owner requested committing the accumulated review fixes and
pulling development again before changing issue 5. Local review fixes were
committed as Backend `9b80d04` and Frontend `269ce5e`.

Backend development contained two incoming commits:

- `56fa0fe`: bounded retry on HTTP 429 during automatic shipping, and use of the
  seller model's current `phone` field before legacy/fallback values.
- `1250311`: passes `actor` to `service.categories(factory, actor, config)`, handles
  an empty list with HTTP 502, and extracts the first category's `id` from the
  actual list response.

Both were merged with the local financial fixes in `dee6ac0`, without conflicts.
Frontend development had no new commits. No shipping implementation was edited
as part of this pull/review, and no branch was pushed.

## Verification

Two temporary in-memory checks ran the actual merged `auto_ship_order` with
synthetic owned order/store data and mocked address/category/quote/book I/O:

- The real category call receives factory, actor and configuration; an
  `[{'id': 7, 'name': 'Fashion'}]` response reaches the quote with category 7 and
  then reaches booking once: passed.
- An empty category list returns HTTP 502 and does not quote/book: passed.

Broader existing check:

```sh
PYTHONDONTWRITEBYTECODE=1 MARTSPLAZA_INTEGRATION_TESTS=1 .venv/bin/python -m pytest -q -p no:cacheprovider verification/test_shipbubble_order_bridge.py verification/test_shipping_booking.py --tb=short
```

Result: **15 passed, 1 failed**. The failing
`test_repeated_booking_returns_original_and_known_reference_recovers` expects
`SB-synthetic` to be absent from the response, while the current booking view
returns its tracking reference. That response field and assertion were not
changed by the two incoming commits. This review does not resolve which public
tracking-reference contract should apply and does not claim the suite is green.
The evidence record remains failed overall to preserve that distinction.

The specific review issue 5 call/response bug is fixed by the owner's commit.
It does not establish correct product category selection, parcel measurements,
contact/address validity or a live courier booking. Those data concerns remain
review issue 6. The reference response/test discrepancy remains open verification
work; no test was weakened to hide it. Tracker and whitespace checks pass.
