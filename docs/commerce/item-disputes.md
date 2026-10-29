# Item disputes: private discussion and exact holds

A paid-order buyer can open a formal complaint for exact eligible item quantities:
missing, incorrect, damaged or misrepresented goods. Buyer and owning merchant
have a focused case discussion, also linked from their store conversation.
Ordinary chat and Marts receive no private case statements. Bodies are encrypted
with case/order/party/entry-specific authenticated context, separate from chat.
Names and public case references identify cases in the UI; database IDs stay internal.

Opening a case reclassifies the exact seller-net share from held or available
funds to disputed funds using deterministic, cumulative minor-unit rounding.
Processing or already paid-out money is never invented or seized: a shortfall
instead creates a financial review requirement and stops new payout claims.
The buyer UI does not expose seller net proceeds, commission or provider costs.
Disputed quantities stop receipt reminders and cannot support release. Existing
active cancellation and dispute quantities cannot overlap beyond the paid scope.

Either party can request support immediately. The original 48-hour deadline also
projects awaiting-support status when a worker is late; the durable worker records
one escalation. Neither statements nor support requests reset the clock or choose
a winner. Participant ownership, private-cookie authentication, CSRF, immutable
entries, exact command replay and bounded pagination apply to all case mutations.
Drafts stay scoped to their case, and direct case links select that discussion.

## Completion boundaries

The human decision/review core, local coverage source and final remaining packing
are now implemented. See [the completion matrix](t04-provider-independent-completion.md)
for the exact E-04 staff-authority, T-05 settlement, E-05 notification and open-policy
boundaries. Photos are supported; documents and videos are not. No provider,
refund or staff-access success is fabricated.

## Private photo evidence

Buyer and merchant can attach JPEG, PNG or WebP after opening a formal case.
The service checks actual decoded format, rejects animation and excessive pixels,
strips metadata, and creates a bounded WebP. Raw files and original filenames are
not retained. Downloads require a current authenticated case participant each
time, with no shared cache, no sniffing, a sandbox policy and attachment delivery.
Public catalog upload/CDN routes never expose the case photo.

The sanitized photo is encrypted with the rotating conversation AEAD key ring,
using separate case/order/store/buyer/entry/author/attachment binding. Bounded
ciphertext is stored transactionally in PostgreSQL alongside immutable evidence
metadata and the case statement. This initial storage choice shares the configured
database and backup/retention lifecycle; it introduces no public bucket or local
filesystem dependency. Keep the key ring with protected database backups.
Rows are read only for the selected discussion page or authorized download.
Large media, video and a separate private object-store adapter are not implemented.

Default limits are 3 MiB input, 12 million decoded pixels, 1600 pixels per output
side, 512 KiB sanitized output, 8 photos per case and 16 per order. Input/pixel/count
limits can be lowered through DISPUTE_PHOTO_MAX_BYTES, DISPUTE_PHOTO_MAX_PIXELS,
DISPUTE_PHOTOS_PER_CASE and DISPUTE_PHOTOS_PER_ORDER. Database hard bounds prevent
accidental unlimited configuration. No photo bytes, keys, filenames or private
case text enter telemetry. Upload intents retain the same command and bytes after
an uncertain response. The audit row and encrypted content commit together;
failed transactions leave neither a photo nor an orphan statement.

An upload does not change the original escalation deadline, decide a resolution,
move money or create review approval. Once support decisions exist, accepted
new-evidence review must explicitly enforce DSP-06; the human review workflow now enforces that window.


## Explicit mutual resolution

Either case participant can propose one outcome for all immutable affected case
quantities: refund without return, return for refund, or keep the affected goods
without a refund. The other participant must explicitly accept the latest
proposal with a strict acknowledgement. Sellers cannot accept their own proposal;
a buyer-requested no-return refund needs the seller's explicit acceptance.
No prose message, timeout or assistant output counts as agreement.

Every intervening case entry (including a photo, statement, support request or
automatic escalation) makes a pending proposal stale. A fresh proposal is required.
A later proposal supersedes the earlier one. Accepted agreements remain immutable;
command retries return their original agreement even after later discussion.
The order lock serializes competing proposals, acceptance and case activity.
Database guards enforce counterpart consent, current sequence, scope and audit.

The agreed state is `resolution_agreed`, with processing still pending. Disputed
quantities remain held and unavailable for duplicate complaints or withdrawal.
Automatic escalation skips agreed cases; original deadlines and earlier support
requests remain in history. Financial-review flags are not cleared. Participants
can still add statements/evidence; this cannot rewrite the agreed outcome or
claim that funds moved. Human decisions and explicit review handling are implemented as described in the completion matrix.

The versioned outcome points to the immutable case quantities and paid allocation
records. It is not a refund quote: no new amount, provider fee, transfer, commission
rewrite, receipt confirmation or stock change is invented. T-05 must validate and
execute the applicable refund/return/release conditions. Seller-fault refunds
retain proportional original-delivery policy and seller/provider return costs;
bank details belong in the secure refund form. A keep-without-refund agreement
still requires verified release eligibility, not immediate payout.

The UI shows the case-wide scope, proposer, stale/accepted state and explicit
acknowledgement. It freezes reviewed terms and command/body on uncertain writes,
locks other case mutations until confirmation, and offers exact-command retry.
Production build and real-API browser validation now pass (E-T04-005), including
stale proposals, counterpart acceptance, lost-response replay and unchanged funds.
E-T04-004 preserves the earlier execution blocker as historical evidence.
