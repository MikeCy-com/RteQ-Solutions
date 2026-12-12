# Automated security release checks

The **Security checks** workflow runs on pull requests to `main`, pushes to `main` and security branches, manual runs, and the weekly schedule. Its **Security release gate** requires every scanner job to complete successfully.

| Check | Coverage and failure condition |
| --- | --- |
| Git history | Gitleaks scans all fetched refs with redaction. A finding or scanner execution error blocks the gate. Each reviewed test-fixture exception in `.gitleaksignore` identifies one commit, file, rule and line. |
| Python | pip-audit inspects the pinned backend requirements and the installed dependency graph with Python 3.11. Bandit blocks high-severity findings at medium or higher confidence. |
| JavaScript | The frontend, mobile app and desktop POS must have committed lockfiles. The lockfile audits block high and critical findings. Invalid reports and registry errors fail the check. |
| Containers | Grype scans the standard Compose builds and the image-only deployment's selected images on Linux AMD64. High and critical findings block the gate even when the scanner has no fix. Grype receives an image archive, and its vulnerability database must be less than five days old. |

Frontend and mobile CI exercise the locked application dependencies. Desktop CI exercises the build tool that downloads native headers and checks their integrity. Production Windows installer signing remains part of the desktop release process.

## Hostinger runtime images

The Hostinger profile pins four private packages by digest for Python, Node, MongoDB 7 and ClamAV. The **Private Hostinger runtime images** workflow builds the source-free AMD64 images. It tests the Python installation and PDF font, builds and serves the frontend with the deployment command, starts authenticated MongoDB, and tests ClamAV with fresh signatures. Every image must pass its runtime test and Grype scan before publication.

Use a manual run on `main` to build replacements. Select publication when new packages are needed. The publication job copies the verified OCI archives to private GHCR packages and checks their registry digests. It records the source commit, platform, scanner, report checksum and image digest in the run artifacts. Update `docker-compose.hostinger.yml` in a pull request using the published digests. The release checks pull those exact references. The Git and volume helpers use pinned public images and have their own compatibility checks.

The read-only registry check compares the Compose pin with the newest published build. A newer digest still requires its own publication evidence and release checks. If the builder on main predates a runtime fix, review the isolated recipe change separately from the app. A successful candidate build has no effect on a published package.

For MongoDB, the container security check rejects different server and initializer references and requires the private RteQ package by digest. After Grype passes, the workflow uses the same local image ID to verify the MongoDB 7.0 series, both Ubuntu runtime package floors, authenticated startup, and encrypted backup and recovery in disposable databases. A failure at any of these steps blocks the release. The rehearsal is independent of the app tests. It cannot certify production data or media backups.

The Hostinger profile fetches application source through the read-only SSH deploy key and installs the committed application dependencies at startup. The published language images contain the runtime. The standard Compose builds package the application in the image. See [Hostinger deployment](HOSTINGER_DEPLOYMENT.md) for registry access and deployment steps.

## Investigating a failed gate

Use the failing job's summary to identify the package and affected version. Update the dependency, lockfile or image and run CI for the resulting commit. Investigate potential credential findings privately. Revoke or rotate any confirmed credential with the corresponding provider. The workflow emits redacted metadata and keeps raw secret findings off the job log.

Repository branch protection, Hostinger deployments and Windows code signing are managed separately. A successful gate records the result for the tested commit, image and advisory database at the time of the run.
