# Store-logo references across deployments

The owner reported missing store logos after the origin-validation change.
Public store records retained generated media URLs under the former development
origin, while catalog responses hid those references and their image routes
returned 404. Host validation had incorrectly become a dependency of persisted
first-party asset identity.

New logo uploads persist an exact relative managed path; API responses build a
current-origin URL only after checking the referenced asset belongs to the store,
is public and is not a product photo. Logo edits validate the same ownership and
persist the same stable path. Clearing the logo clears its reference. Public and
merchant store DTOs use the validated canonical URL, not the old stored hostname.
Replacing, revoking and suspending logos retain their existing visibility rules.

Migration `r03b20261125c` repairs existing absolute generated references only by
joining their exact asset ID to a public, non-product asset owned by that store.
Deleted stores, other stores' assets, revoked assets, query/fragment URLs,
userinfo and arbitrary UUID substrings are excluded. This one-time repair never
fetches or authorizes the old hostname. Runtime absolute references still require
an explicitly configured origin; arbitrary external image URLs remain rejected.
No environment-specific host is hardcoded in the repair or application.

Fresh migrations and 41 focused real-database checks passed locally, including
repair replay, origin changes, ownership/privacy rejection, image publication and
store/workspace APIs. The existing foreign-origin rejection test is unchanged.
The required hosted full-suite/image/deployment gates and the affected public
logo URLs must pass before recording deployed recovery.

Downgrade does not guess or restore an obsolete hostname. Keep the compatible
relative-reference reader in rollback images; origin-sensitive older application
revisions cannot interpret the repaired data. This migration changes no image
bytes and cannot restore missing storage objects; any storage recovery must be
reported separately from reference repair.
