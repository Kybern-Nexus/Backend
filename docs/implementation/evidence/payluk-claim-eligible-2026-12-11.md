# Eligible seller claim — actual sandbox observation

11 December 2026, continuation of the retained 10 December claim fixture. No new
customer, escrow or funding was created; no buyer confirmation, refund or payout
was submitted. The sole new financial request was the journal-fenced eligible
GET claim. Subsequent calls were reads.

| Evidence | Actual observation |
| --- | --- |
| Pre-claim verify, 12:42:25 UTC / 13:42:25 WAT | OPENED / ONGOING |
| Claim response, 12:42:31 UTC / 13:42:31 WAT | HTTP 200, message `Funds claimed successfully`, state OPENED, status CLAIMED |
| First independent verify, 12:42:37 UTC | OPENED / CLAIMED, completedAt null |
| Second independent verify, 12:43:59 UTC | OPENED / CLAIMED, completedAt null |
| Seller wallet, 12:44:06 UTC | mainBalance 0, escrowBalance 980, wallet currency NG |
| Seller history, 12:42:51 and 12:44:13 UTC | No matching escrow credit |

The NG wallet code is documented in the provider's wallet example. The lab report
now explicitly recognizes NG alongside NGN, converts the exact amounts to kobo,
and distinguishes held balance from spendable main balance. This changes only the
diagnostic projection, not any application money/currency contract.

The original amount was ₦1,000 with the seller-paid provider fee. These reads show
₦980 held and ₦0 available; an HTTP 200 or the text “Funds claimed successfully”
was not treated as a cash release. This observed OPENED/CLAIMED shape differs from
the documentation's CLOSED/CLAIMED description and is consistent with support's
claim-activation interpretation. It does not by itself prove a fresh 24-hour
notification deadline, actual notification delivery or eventual automatic payout.

## Remaining observation

Keep the fixture OPENED/CLAIMED and **do not claim it again**. Use read-only
`observe` and the EC2 callback correlation check. If the support-described
24-hour period starts with this request, observe again after approximately
**12 December 2026, 13:43 WAT**, allowing a timing margin. That is an observation
target, not a provider-verified release deadline. Do not tell a buyer funds will
release at that exact time until the provider's timing is established.

The independent dispute control remains separate; it cannot prove that a dispute
raised during this pending claim interrupts release. No dispute was submitted
against this retained fixture, so its automatic-release behaviour can be observed.

Actual provider callbacks still require evidence from the deployed authenticated
intake. No manually signed callbacks or fake provider events were sent. An
application-side notification flow was not enabled solely from these readings.

## Verification and continuity

65 local tests passed (claim lab, exact-money transport and webhook contracts),
including new OPENED/CLAIMED-without-credit and NG held/main balance cases. Runtime
code retains its buyer-confirmed release and financial-review safeguards.

The private continuation journals and bundle were refreshed with the acknowledged
eligible-claim fence. Use the updated bundle; an older downloaded snapshot is not
a current action journal. Public evidence contains no key, customer ID, payment
token, email or transaction ID. The detailed sanitized readings are in the adjacent
JSON report. Tracker status remains scoped; no completed 24-hour release or live
acceptance is claimed.
