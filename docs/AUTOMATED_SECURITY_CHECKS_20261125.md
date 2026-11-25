# Automated security release checks — 25 November 2026

## What is configured
The independent Security checks workflow runs for pull requests to main, pushes to main/security branches, weekly on Monday at 04:23 UTC, and manual dispatch. Its aggregate **Security release gate** fails unless every required job succeeds. It does not deploy, modify repository settings, or use production credentials.

- Gitleaks: scan checked-out Git history with full redaction, a read-only checkout, network disabled, and no Docker socket. Scanner failure or potential leak fails the check; reproduce privately with redaction and rotate/revoke confirmed credentials before considering history cleanup.
- pip-audit: strict audit of the pinned backend requirements, including all listed packages; any reported vulnerability or failed audit blocks the job. The current requirements are version-pinned but do not include artifact hashes.
- Bandit: high-severity Python findings with at least medium confidence block the check. The audit reports counts only to CI logs. This is not a complete JavaScript or Python security review.
- npm/Yarn: require a committed lockfile, audit frontend, mobile, and desktop POS dependencies, and block high/critical findings or invalid reports. No audit-fix command or automated package upgrades. Registry advisory queries disclose dependency names/versions to the registry, not customer data. The Yarn Classic registry audit endpoint and report shape must be tested against the actual runner.
- Grype: scan candidate backend, frontend and Mongo initialization builds plus MongoDB, Hostinger Python/Node/Git base images and the proposed ClamAV service. Block high/critical vulnerabilities even if a fix is unavailable. Vulnerability database age limit: 120 hours. The scanner receives a read-only image archive, not the Docker socket.
- Dependabot: weekly update proposals for pip, npm/Yarn, GitHub Actions and Docker; limited open PRs. Never auto-merge updates.
- Docker build context excludes environment files, common credential files, private keys, local credential directories and backup formats. This is defense in depth, not proof that no secrets have ever entered an image or Git history.

## Known blockers and release procedure
1. The frontend yarn.lock and desktop POS package-lock.json were not found on main; mobile/package-lock.json is present. The relevant new checks deliberately fail until reviewed lockfiles are generated and committed. Do not bypass them by generating a new resolution only inside the audit job. After lockfiles are reviewed, change builds to consume the exact locks (including the separately installed frontend runtime packages). The current Hostinger image-only profile installs packages at startup; scanning its base images does not prove the final running package graph is safe.
2. GitHub Actions issue #38 must be resolved. Run the full security workflow on a disposable hosted runner, verify every scanner invocation, current advisories and database downloads, then investigate findings and regenerate lockfiles. Do not print raw secret/source reports in issues or CI logs.
3. Review scanner versions/digests, tool dependencies, and platform compatibility. Gitleaks and Grype images use explicit published linux/amd64 digests; action references are pinned to commit SHAs. Python audit tool versions are pinned but their transitive dependencies are not yet hash-locked.
4. Enable dependency graph and available repository security features in GitHub settings; review access permissions. Only after a successful workflow run, configure the main branch ruleset to require the Security release gate and existing CI checks, and disable unreviewed bypasses as appropriate. This PR does not modify rulesets or Hostinger's manual deployment path.
5. Build reproducible immutable release images, record and review their digests, scan those exact images before promotion, and make the production deploy mechanism enforce the approved digest and CI result. Rebuilding or installing dependencies at deployment time is not equivalent to promoting a scanned artifact.
6. Integrate #35, #42–#47 and other overlapping changes; independently verify staging, backup recovery, runtime firewall, access controls, malware scanning and payment flows. A passing vulnerability scan is not proof that the application is secure.

## Validation in this session
13 local unit tests for the fail-closed report parser passed, with exact Git blob SHA-1 matches for the parser and test module. Static read-back assertions passed for the workflow's least privilege, credential handling, gate dependencies, pinned scanner image digests, scheduled checks and lockfile enforcement. Actual security scanner execution, GitHub Actions workflow startup, dependency findings, image builds, and production enforcement remain unverified. No production data, live infrastructure, repository rulesets or credentials were changed.

References:
- https://github.com/gitleaks/gitleaks/pkgs/container/gitleaks
- https://github.com/anchore/grype/pkgs/container/grype/1076215583?tag=v0.116.1
- https://github.com/pypa/pip-audit
- https://github.com/PyCQA/bandit
- https://classic.yarnpkg.com/lang/en/docs/cli/audit/
- https://docs.npmjs.com/cli/commands/npm-audit/
- https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/secure-your-dependencies/configure-version-updates
