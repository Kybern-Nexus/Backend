# Engagement and verified feedback

E-02 implements counted product likes, private account saves, verified purchase
reviews, participant threads, reporting and audited moderation. Likes/saves do
not reserve stock or preserve a price. There is no store-following feature.
Account-backed like/save writes preserve E-01 learning by recording the signal in
the same transaction only when current server-stored personalization consent is
enabled; client-side consent caches are not authority.

## Purchase eligibility

The order must belong to the requesting buyer and have immutable verified
handover evidence. Only positive quantities in the actual frozen handover scope
qualify. Payment, packing, a delivery estimate, seller readiness and a canceled
item do not establish review eligibility. An open dispute or a later refund does
not remove eligibility for an item actually received. Reviews have no authority
to confirm receipt, resolve disputes or release money.

Product and store reviews are independent. Each purchase/target has one original
rating and text, preserved by database triggers. Identical retries return the
original; changed submissions receive a conflict and should become follow-ups.
The buyer and that store's merchant may append immutable comments. Request
identifiers are actor-bound; another store cannot join the thread.

## Public feedback and safety

Public DTOs contain ratings/text, generic buyer/merchant author labels and public
thread references, not account identities, order references or abuse reports.
Pagination and input lengths are bounded. Cookie-authorized mutations require
CSRF verification and are rate limited. Blank feedback and obvious email/phone/
account-number exposure are rejected. This is basic prevention, not a complete
personal-information classifier; React renders feedback as text.

Low ratings prompt optional contact/reporting without blocking publication.
Reporting records a private abuse request and never automatically hides content.
Honest criticism and open disputes are not moderation grounds.

## Moderation

The product owner approved hide/restore for personal information, spam, threats
and abuse. The default-denied server authority seam accepts only verified staff
decisions, with immutable staff/evidence/command/sequence audit records. There
is no public route that accepts a staff role or final moderation outcome. E-04
must supply real privileged authorization and staff acceptance.

Hidden reviews are excluded from public lists and rating aggregates. Hidden
comments and their photos disappear from the public thread; original content
remains for accountable review and restoration. Participant controls reflect
hidden status. Suspended/withdrawn target visibility is checked independently.

## Photo follow-ups

Only the reviewing buyer may publish photo follow-ups, each with a caption and
explicit public-publication acknowledgment. Up to three photos may be attached
to a review through separate immutable comments. The original rating/text is not
replaced. Upload commands bind caption, actor and raw-byte SHA-256 so retrying a
lost acknowledgment cannot create another photo comment.

The configured media driver produces 320/768/1600 WebP derivatives after bounded
raster decoding and metadata removal. SVGs, animations, oversized uploads and
excess pixel counts are rejected. Filenames and arbitrary image URLs never
become storage authority. Request bodies are bounded before multipart parsing.

Local storage uses a separate `private/reviews` namespace. S3-compatible storage
requires `MEDIA_REVIEW_PRIVATE_BUCKET`, distinct from `MEDIA_PUBLIC_BUCKET`;
Compose uses `MP_MEDIA_REVIEW_PRIVATE_BUCKET`. Configure this bucket to deny
public access and keep the local media root outside direct static hosting.
Catalog bucket behavior is unchanged. Never expose review storage directly via
a public bucket/CDN URL: same-origin photo reads recheck review/comment/target
visibility and use private/no-store headers so moderation takes effect.

Normalized files have UUID-generated immutable keys. Objects without committed
DB references have no application public authority. Failed commit
acknowledgments preserve files for idempotent recovery, matching the existing
catalog media strategy; physical orphan reconciliation remains an operational
storage task, not permission to publish an unreferenced file.

## UI and API entry points

The approved feed card uses actual counts and account state. Product saves and
signed-in saved-product pages use the same private API; guest device saves stay
separate and are not silently imported. Product feedback appears on the product
page, store feedback in its Customer Reviews tab. Orders with verified handover
link to `/orders/{order}/review`; UI labels use names, never internal identifiers.

- `/api/v1/engagement/products/{product}/likes`: public count.
- `/api/v1/engagement/products/{product}/me`, `/engagement/me`: private state/list.
- PUT/DELETE `/api/v1/engagement/products/{product}/{like|save}`: idempotent changes.
- `/api/v1/reviews/purchases/{order}/eligibility`: owned eligibility and originals.
- POST `/api/v1/reviews/purchases/{order}/{product|store}/{target}`: publish review.
- `/api/v1/reviews/{product|store}/{target}`: public list/aggregate.
- `/api/v1/reviews/threads/{review}/comments`: public reads/participant append.
- `/api/v1/reviews/threads/{review}/reports`: private report recording.
- `/api/v1/reviews/threads/{review}/photos`: acknowledged buyer photo upload.
- `/api/v1/reviews/photos/{photo}/{width}.webp`: visibility-checked derivative.

Actual staff moderation activation is intentionally pending E-04, not an
ordinary merchant permission. External notification delivery remains E-05/E-07;
recording a report does not claim a staff notification or response deadline.
