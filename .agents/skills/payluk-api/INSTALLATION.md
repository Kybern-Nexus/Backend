# Project-local Payluk skill installation

Installed at the owner's request on 2026-11-24 using the manual installation
method in https://docs.payluk.ng/guides/ai-agent-skill.

- Upstream: https://github.com/jerozeek/payluk-api-skill
- Revision: `85f7828a626914a9799629e6c0e113f6ee5e867f`
- Skill metadata version: `1.0.2`
- Location: `.agents/skills/payluk-api`
- License: MIT; upstream notice is preserved in `LICENSE`.

No credentials are needed for installation. Bundled API helpers were not run.
The upstream skill is retained unchanged; this installation note is local.

Use the skill as a reference, alongside current official endpoint documentation.
At installation, its 10-requests/minute and deposit guidance differed from the
current documentation (60/minute; deposits described as unsupported). Do not
change production behavior from an older skill example without checking the
current endpoint contract. No rate or deposit behavior was changed by installing
this skill. Provider documentation describes API behavior, not acceptance of
MartsPlaza's commission waivers, KYC delegation or partial-release requirements.
