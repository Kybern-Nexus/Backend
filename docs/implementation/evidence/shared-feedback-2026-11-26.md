# Shared frontend feedback

Recorded 26 November 2026, Frontend `0cdb88b` plus shared-controls/feedback working
tree. This is UI component and application-build acceptance. It does not certify
Payluk/Shipbubble execution, change financial policy, or advance a release gate.

## Components and adoption

- `ToastViewport` (`frontend:components/ui/toast-viewport.tsx`), mounted once in
  the root layout, centralizes position, visibility limit, dismissal and theme.
- `notify` (`frontend:lib/feedback.ts`) centralizes success/error/info/warning
  messages and explicit-ID deduplication. Existing feature, context and Axios
  notification calls now use it. Raw exception objects receive safe fallback
  text; notification strings are rendered as text. SSR calls do not emit toasts.
- `InlineAlert` (`frontend:components/ui/inline-alert.tsx`) provides persistent
  error/success/warning/info feedback. All 119 existing inline error alerts and seven explicit success notices now
  use the shared alert. Existing content, roles,
  conditions, paragraph/div semantics, IDs and screen classes are retained.
  Existing explicit success notices also use it; ordinary loading messages remain
  status messages. Financial errors stay inline when a toast is dismissed.
- `ConfirmationDialog` (`frontend:components/ui/confirmation-dialog.tsx`) reuses
  the existing native `Modal` for focus containment, background inertness, Escape,
  backdrop dismissal and trigger focus restoration. Cancel is first; pending
  actions cannot be repeated or dismissed. Promise failures remain visible and
  callers own actual success/open state. No automatic financial action or state
  change is inferred from displaying a prompt.
- Delete and seller-upgrade confirmations use it. The richer checkout-phone and
  order-cancellation/dispute forms use the same accessible `Modal` foundation;
  their domain-specific forms and acknowledgements remain in place.
- Guidance and future adoption rules are in
  `frontend:docs/components/feedback.md` and `frontend:AGENTS.md`. No new dependency
  or action version was introduced. Existing uncommitted select/dropdown work is
  preserved and tested in the same component suite.

## Verification

The shared-controls browser fixture exercises real components on Chromium desktop
and mobile. Feedback cases cover safe initial focus and Tab wrapping,
Escape/trigger restoration, cancelled actions, duplicate pending clicks,
pending dismissal guards, failed operations and retry/cancel, toast live roles,
explicit-ID duplicate handling, safe non-string fallback and persistent payment
errors after notification dismissal. No customer/provider data or transaction is
used. Existing select/dropdown checks remain in the suite.

The first feedback browser run revealed that Toastify assigns the live role to
the toast root, rather than a descendant. The locator was corrected to assert
the root's `alert` role and visibility; no notification behavior or acceptance
expectation was removed. A mechanical overlay edit was corrected before the final
TypeScript/build checks. No failing check is accepted as passing.

One resource-contended run passed 15 checks but timed out during the mobile
Shift+Tab command. With concurrent builds finished, the same complete suite and
assertions passed **16 tests in 51.2 seconds**. No timeout/assertion was relaxed.

Final results are recorded in E-R01-007 after all required checks finish. Financial,
provider, deployed-device and independent security acceptance remain separate.

## Final results

- Actual Chromium acceptance: **16 passed** (eight desktop, eight mobile),
  including the preceding shared select/dropdown scope.
- TypeScript validation: passed; final Next.js build also completed its full
  TypeScript phase after named-error cleanup was added.
- Full frontend lint baseline: clean, no allowances.
- Next.js and Cloudflare/Vinext production builds: passed on final runtime code.
- Immutable workflow action references and whitespace checks: passed.
- Component guide, adoption rules, CI browser checks and tracker updated.

No release status or provider gate is advanced. Existing shared-controls changes
remain alongside this work, uncommitted and unpushed until requested.
