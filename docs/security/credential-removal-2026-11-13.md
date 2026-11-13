# Obsolete credential cleanup — 13 November 2026

The product owner authorized removing the obsolete ngrok token and Redis
passwords everywhere. Three distinct values were scrubbed from all 13 writable
backend branches, including main, development, legacy feature branches and
Dependabot branches. There were no tags. The atomic push used an exact
force-with-lease for every branch, and the resulting remote heads were verified.
Current development application files were unchanged; only their history changed.

The isolated sanitized mirror contained 5,768 stored Git objects; the cloud
checkout contained 5,798 after preserving and sanitizing its existing stash.
All stored object contents were checked against the obsolete values: zero
matches remained. Complete-history Gitleaks subsequently reported zero
unresolved findings. Its 43 exact exclusions are reviewed non-secret source
hashes, HTTP header constants and a synthetic observability canary; no historical
credential was excluded. Temporary plaintext replacement rules were deleted.
Root local environment files in both application repositories did not contain
these obsolete values and were left intact. Frontend history needed no rewrite.

The backend development head at the rewrite changed from `cf75d33` to `26a9429`.
Evidence recorded before this cleanup retains historical revision identifiers;
its source hashes remain useful, but old ancestry must never be merged back.
The sanitized revision map is retained in
`../implementation/evidence/r-03-history-revision-map-2026-11-13.json`.

## Engineers: resynchronize before your next push

Use a fresh backend clone. Do not run a normal pull/merge from an older clone:
that can put the removed history back into GitHub. Preserve any uncommitted work
as privately reviewed files or a carefully reviewed patch, reapply it to the new
clone, and ensure it does not contain obsolete credentials. Do not push old
branches, tags, bundles or stashes. Delete the superseded checkout after saving
needed local configuration/work. Obtain any still-required secrets from the
appropriate secret manager; never copy them into Git, issues or chat.

The cloud checkout has already been synchronized. Other engineers' computers,
old CI artifacts, backups and external clones cannot be erased from this session;
their owners must remove obsolete copies. Do not use the sanitized cloud stash
as a shortcut for restoring old remote ancestry.

## GitHub repository owner: retained refs/cache follow-up

GitHub retains read-only pull-request refs and cached commit views after branch
history is rewritten. The isolated rewrite covered 41 affected pull refs, but
those refs cannot be replaced by an ordinary Git push. Contact GitHub Support
using GitHub's sensitive-data-removal process and request cleanup for
`Kybern-Nexus/Backend`. Provide the first changed commit and affected PR-ref
metadata from
`../implementation/evidence/r-03-github-history-cleanup-handoff-2026-11-13.json`
privately; do not
include the removed values. Ask Support to remove cached views and retained
sensitive objects/PR refs, and confirm when complete. A fresh normal clone being
clean does not establish that GitHub's retained copies are gone.

Revocation of the ngrok token and replacement of any still-used Redis passwords
have not been confirmed. Removing Git copies does not invalidate a credential
someone already copied. In ngrok, revoke the obsolete authtoken through the
account dashboard. For any Redis instance that used these passwords, replace its
credential and update authorized clients through its secret manager. If those
accounts/services no longer exist, record that verification instead. This
account-level follow-up remains open; no credential validity check was attempted.
