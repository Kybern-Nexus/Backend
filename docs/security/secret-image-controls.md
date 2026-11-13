# Secret and image scan controls

CI uses checksum-locked Gitleaks and Trivy CLI releases from their official
upstreams. See `scripts/security-tools.json` for archive and binary hashes.
The installer currently supports Linux amd64. No commercial action license is
required. Scanner/tool availability errors fail the job; they never mean clean.

The full-history secret job fetches complete Git history and scans every
reachable commit, including secrets removed from the tip. Each run first proves
the actual scanner accepts a clean repository and blocks a disposable,
never-issued token, including after that token is deleted from the tip. No
provider is contacted with the synthetic token. Shallow checkouts are rejected.
The built-in default rules are explicit; repository-wide custom rule suppression
and inline `gitleaks:allow` bypasses are disabled. The only permitted exclusions
are exact reviewed non-secret fingerprints in `.gitleaksignore`. Never add a
real credential to that file just to pass CI. History with an exposed credential
requires removal and account-level revocation; deleting the latest file alone
is insufficient.

Build publication requires verify, dependency security and secret-scan jobs.
After building, PR runs scan the locally loaded image; push runs scan the exact
published digest. Deployment waits for the build job, so a failed image scan
blocks it. This preserves the existing image attestations and registry flow:
the push image exists in the registry before scanning. This is a deployment
gate, not a guarantee that an unscanned image is never published. External
automatic deployment systems must also honor the GitHub checks.

Image policy blocks HIGH, CRITICAL and UNKNOWN vulnerability severities, whether
or not a fix exists, and end-of-life operating systems. LOW/MEDIUM counts remain
visible. Repository ignore files, inherited TRIVY bypass flags and
`ignore-unfixed` filtering are disabled. Update/rebuild and retest the final
candidate; an older cached image report is not release acceptance. Any future
exception needs a reviewed, explicit policy rather than a silent scan bypass.

Raw scanner logs, credential matches, image configuration and raw reports stay
inside private temporary directories and are deleted. CI uploads only the
allowlisted JSON summaries (counts, rule IDs/severities, status), retained for
14 days. Never upload raw reports or environment files. Use a private local
review if detailed triage is required; redact values and do not paste secrets.

On a Linux amd64 engineering environment:

```sh
python3 scripts/security_scan.py install gitleaks --directory /tmp/martsplaza-tools
python3 scripts/verify_security_canary.py --tool /tmp/martsplaza-tools/gitleaks
python3 scripts/security_scan.py secrets --tool /tmp/martsplaza-tools/gitleaks
python3 scripts/security_scan.py install trivy --directory /tmp/martsplaza-tools
python3 scripts/security_scan.py image --tool /tmp/martsplaza-tools/trivy --image YOUR_IMAGE_DIGEST
```

Exit 0 means the configured policy passed; 1 means findings block clearance;
2 means the scan failed or was incomplete. These controls do not replace
repository protections, credential revocation, GitHub retained-history cleanup,
independent assessment, model/provider acceptance or deployment verification.
