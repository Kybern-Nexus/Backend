# Payluk completion checklist

Status: 17 November 2026. Buyer payments remain disabled. Test collection and
signed webhook receipt are proven separately from synthetic application tests.
A completed provider-backed MartsPlaza order financial lifecycle is not proven.

| Work | Status | Remaining acceptance |
| --- | --- | --- |
| Test API authentication, escrow/session creation, simulated collection | Implemented/tested | Connect consent/onboarding and approved buyer checkout; repeat against real bound application accounts |
| Durable canonical funding reads and gated receipt/stock/ledger application | Implemented, synthetic application evidence | Provider-backed order funding and recovery acceptance |
| Missing funding webhook discovery | Implemented | Owner-side dispatcher verification with the updated build; provider rate/capacity acceptance |
| Signed adverse outcomes, indexed safety checks, assigned MFA staff review | Implemented, synthetic application evidence | Provider-backed adverse outcome acceptance |
| Periodic canonical settlement-change monitoring | Escrow status implemented; transaction monitoring pending | Add independent buyer payment reversal reads; validate actual provider lifecycle and account capacity |
| Bank refund verification and execution | Pending/provider-dependent | Buyer credit/bank correlation, exact net/fee/delivery amounts, duplicate-safe requests, unknown outcome recovery and partial-item/quantity policy |
| Seller release, commission settlement and withdrawals | Pending/provider-dependent | Partner custody/release timing, merchant attribution, 3% pre-promotion commission/waiver, bank verification, failures/reversals and reconciliation |
| Checkout launch | Pending | Approved UI with real contracts, complete provider-backed lifecycle, operational/security acceptance; then deliberate enablement |

Do not equate Payluk wallet credit with bank receipt, or a local staff review
hold with a remote provider freeze. Staff cannot certify financial finality or
move money. No provider write should be enabled merely to satisfy this checklist.

Provider confirmations needed: item-level custody/disputes and partial refunds;
refund transaction correlation and bank completion; net fee and delivery refund
rules; commission split/collection; merchant withdrawals/KYC; release timing that
preserves verified receipt plus MartsPlaza's dispute window. Resolve unsupported
capabilities explicitly before changing agreed product behavior.
