# Shared frontend selection and dropdown controls

Recorded 26 November 2026 against Frontend `0cdb88b` plus the shared-controls
working tree. This is scoped component/UI acceptance, not financial/provider or
whole-application release approval. No backend runtime or financial policy changes.

## Implementation

- `frontend:components/ui/select.tsx` is the shared native selection primitive.
  All 55 inline native selects across application features use it; the old
  Material UI `SelectTag` now delegates to it as a compatibility wrapper.
- Native labels, IDs, option values, change handlers, required/disabled states,
  form submission/reset and React 19 refs are preserved. Existing approved screen
  classes remain; common focus/disabled defaults are shared.
- `frontend:components/ui/dropdown.tsx` centralizes controlled opening,
  expansion/content association, outside pointer/focus dismissal, Escape/trigger
  focus restoration, ArrowDown entry and normal Tab navigation.
- PlatformHeader and the legacy profile use it while retaining their existing
  account actions, links and panel styling. It uses disclosure/native controls,
  not incomplete ARIA menu semantics. An unused static demo is not used by the app.
- The approved handoff's native field styles and merchant fulfilment reference
  were inspected. No replacement page design, combobox, provider data or new
  application UI dependency was introduced.
- Usage guidance: `frontend:docs/components/shared-controls.md`.
- `npm run test:controls` uses an isolated Vite/React fixture, actual shared
  components and Playwright. Desktop and mobile viewport/touch configurations
  cover the same behaviors. The existing pinned-action frontend verification
  pipeline now runs it after installing Chromium.

## Verification scope

Required selection validity, visible option labels versus submitted values,
disabled state, form reset and ref focus; dropdown keyboard opening,
Escape/focus restoration, outside pointer/focus dismissal, action selection,
and Tab traversal without a focus trap. Synthetic UI fixture only: no buyer,
merchant, provider account, bank transaction or real order was involved.

During validation, a malformed legacy-profile edit was corrected before the
successful TypeScript run. The first browser assertion attempted to serialize
`ValidityState`, whose properties are not enumerable; it was corrected to read
`validity.valueMissing` directly. The required-invalid behavior and expectations
were retained. Production build initially hit the workspace's restricted child
process environment; validation was rerun with sandbox network permission.

Final results are recorded in tracker evidence E-R01-006. Existing provider and
release acceptance gates remain unchanged.

## Final results

- TypeScript route/type checks: passed.
- Full lint baseline: clean, no allowances.
- Next.js production build: passed.
- Cloudflare/Vinext production build: passed (existing static route classification
  and config-loader advisory messages remain).
- Actual Chromium component acceptance: **8 passed**, four desktop and four mobile.
- Immutable workflow action checks and whitespace checks: passed.
- Shared-controls browser acceptance is wired into frontend CI.

No live deployed browser session or financial/provider integration was exercised
in these component tests. No release gate or unrelated task status is advanced.
