# Payluk sandbox seller release after roughly 24 hours

Read-only verification on 14 December 2026 used the original 10 December synthetic ₦1,000 escrow. All times below are WAT.

| Event | Provider evidence |
| --- | --- |
| 11 December, 13:42:31 | Eligible claim acknowledged. Escrow OPENED/CLAIMED. |
| 11 December, 13:44 | Escrow still open. Seller had ₦980 held and ₦0 available, with no matching credit. |
| 12 December, 14:00:00 | Provider completion timestamp. Exactly one successful ₦980 seller credit linked to the original escrow was created in the same second. |
| 14 December, 09:50 | Independent reads returned CLOSED/COMPLETED, ₦0 held and ₦980 available. |

Payluk released the funds without another claim, buyer receipt confirmation or dispute on this fixture. Its completion timestamp was 24 hours, 17 minutes and about 28 seconds after the acknowledged claim. This measures claim acknowledgement to seller-wallet credit. Evidence still needed includes the buyer notice and its start timestamp, matching authenticated callbacks on EC2, and the effect of a dispute filed during an active claim. The separate dispute control did not exercise that timing. The MartsPlaza seller-request action remains gated and live acceptance remains pending.

The adjacent JSON records the redacted provider evidence.
