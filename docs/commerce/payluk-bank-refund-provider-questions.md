# Payluk support draft — exact refund funding and minimums (not sent)

MartsPlaza is a product of Kybern Nexus Limited. We have confirmed the following
with isolated synthetic customers and test keys:

1. A ₦10,000 seller-paid escrow with ₦200 fee resolves as REFUNDED, but only
   ₦9,800 credits the buyer's wallet; the credit is visible in canonical history.
2. A seller-to-buyer wallet-transfer supplement of ₦200 is rejected. Tests reject
   both ₦200 and ₦900 for the ₦1,000 minimum; a ₦1,000 intent is accepted.
3. Bank withdrawal intents reject ₦900 and accept ₦1,000 with ₦10.75 fee.

Our amended policy retains actual original processing fees on disclosed voluntary refunds after buyer confirmation. For protected seller-fault refunds, the seller remains responsible for the original escrow fee; the buyer pays only a separate disclosed bank withdrawal fee.
Please provide the supported API sequence for funding the exact ₦200 shortfall
without over-debiting the seller or over-crediting the buyer. Is there a direct
bank refund, a merchant-funded exact balance credit below ₦1,000, or a setting to
refund the principal in full and charge the original fee to the seller separately?

Our owner has approved refunds into the provider-held buyer wallet, with separate
bank withdrawals. Small credits remain there until the minimum bank amount and
separately quoted fee can be covered. Please confirm the custodial/customer
account contract. Wallet credit and bank receipt remain separate financial events.
The voluntary-refund policy is resolved; an exact seller-fault original-fee funding mechanism is still required.

Please also confirm the exact refund-credit/withdrawal correlation, final bank
credit fields, duplicate/unknown-outcome behavior, approval/OTP requirements,
partial item/quantity and proportional-delivery refund sequence. We have not
executed a bank withdrawal, enabled buyer payments or moved real funds.

No credentials, bank account numbers or private transaction references are in
this draft. Test references can be supplied privately through your support channel.
