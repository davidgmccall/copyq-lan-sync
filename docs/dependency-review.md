# Dependency and release review (CQ8f.3)

## Licensing decision

The maintainer approved GPL-3.0-or-later for original project code and
documentation in CQ8f.3a. The full GPLv3 text is in [LICENSE](../LICENSE),
with the project grant and attribution in [COPYRIGHT](../COPYRIGHT).
PyQt6 is GPLv3/commercial, not LGPL. The project license is GPLv3-compatible;
third-party code and independently installed dependencies retain their own
terms. Do not bundle binaries or imply that separate installation resolves
every distribution obligation. Review source provenance, copyright ownership
and third-party notices before public release. This is a technical review,
not legal advice.

Upstream references: [Riverbank PyQt licensing](https://www.riverbankcomputing.com/software/pyqt),
[Qt licensing](https://doc.qt.io/qt-6/licensing.html),
[CopyQ upstream](https://github.com/hluk/CopyQ),
[Python license](https://docs.python.org/3/license.html).

## Inventory and vulnerability review

[SPDX dependency inventory](dependencies.spdx.json) lists declared direct
runtime and development dependencies (no bundled third-party packages).
It is an incomplete, versionless source-level SBOM, not an installed-system
SBOM. Platform and package versions must be resolved on each supported host.
CI writes `os-packages.tsv` after testing. Retain package versions and review
actual OS advisories for Python, Qt/PyQt, CopyQ, OpenSSH, systemd and other
installed packages. Debian: https://security-tracker.debian.org/tracker/ ;
Ubuntu: https://ubuntu.com/security/notices ; openSUSE: https://www.suse.com/security/ .
No pip/npm runtime lockfiles are present; pip-audit alone would not cover these
OS dependencies. A version-resolved CVE review is still required. Do not claim
zero vulnerabilities from this inventory or from a source scan.

## CI hardening

GitHub actions pinned to full release commits: [checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1)
and [upload-artifact v7.0.2](https://github.com/actions/upload-artifact/releases/tag/v7.0.2).
Both pipelines pin the official multi-architecture index digests for
[Ubuntu 24.04](https://hub.docker.com/layers/library/ubuntu/24.04/)
and [Debian trixie](https://hub.docker.com/layers/library/debian/trixie/).
The Debian digest was listed for the November 4 image; update pins periodically
and verify registry availability during hosted CI. Signed distro repositories
remain mutable for security updates. No full reproducible dependency lock or
container vulnerability scan is claimed. The CI bootstrap upgrades disposable
containers only. GitHub token permissions are read-only; checkout credentials
are not persisted. Never run untrusted merge requests on personal runners or
expose secrets; use isolated hosted runners and review CI changes.

## Static analysis

`bash test.bash --strict` now includes a small AST policy, narrow credential
pattern checks, pin checks and inventory cross-reference checks plus four
negative/positive fixture tests. This is not a substitute for full static
analysis. `bash test.bash --coverage` also enforces an 80% combined Python
line/branch threshold. Real PyQt6 rendering and real SSH are still live tests.

For separately installed, trusted tools, run:

```bash
command /usr/bin/python3 -B ci/quality.py --external
```

This runs Ruff (E9/F), Bandit (medium/high severity), and ShellCheck (warning
or higher). Missing tools or findings give a nonzero exit. Do not silence
findings wholesale; review, fix or document each. The first host audit ran all three analyzers. Bandit and ShellCheck passed;
Ruff identified six findings, addressed in CQ8f.3b. Repeat all three before
release. The configured analyzer scopes are limited, not exhaustive.
No automatic downloads, sudo or package manager use occurs on workstations.
The built-in scanner is heuristic, reports only locations for possible secrets,
and cannot guarantee absence of credentials. Review all tracked files,
including screenshots, before first commit. Do not commit private settings,
received files, logs, keys or development archives.

Historical CQ8f.3 release gates included third-party provenance, external
analyzer triage, version-resolved dependency review, live acceptance and hosted
CI. See the version readiness status below.

## CQ8f.3a installed inventory

`python3 -B ci/installed_inventory.py --output /path/outside/source/inventory.spdx.json`
records installed Debian-family package versions, source package versions and
architectures for relevant dependencies, with unresolved dependencies listed
explicitly. It does not collect clipboard data, SSH information, hostnames,
package repository URLs, or private settings. The inventory is not a complete
transitive SBOM or a CVE scan. CopyQ installed outside the package manager
requires manual version and provenance verification. Other distributions
require their own package inventory and advisory review.

On Ubuntu, Canonical's [security-status documentation](https://ubuntu.com/pro-client/docs/en/docs/references/commands/)
and [OVAL advisory data](https://ubuntu.com/security/oval) describe complementary
security checks. A cached APT candidate version is not a vulnerability result;
review official advisories and third-party builds separately. No full CVE
clearance is implied by the local audit.

## Version 1.0.0 readiness — 2026-12-22

The corrected standalone runtime passed 204 offline regression cases (including
31 mocked JavaScript cases), 82% combined Python line/branch coverage, and
Ruff, Bandit and ShellCheck within their configured scopes. Five desktop
migrations and 20 directional SSH hostname probes passed; one connection
required retesting. User reports indicate normal operation. These are limited
field results, not an independent security assessment or a fresh-login test.

The source inventory contains project code, test fixtures, documentation,
three synthetic screenshots, CI definitions and the GPLv3 license text.
No third-party binary distribution is intended. The project was extracted
from its original private workstation implementation; the maintainer confirmed distribution rights for the included source, documentation and images under the stated license. Inventory review alone cannot establish authorship or rights.

A limited local Qt package review found installed versions below selected
security-fix thresholds and no adequate cached standard-repository candidates
at that time. Full version-resolved review across the supported platforms
(including independently installed CopyQ builds) is outstanding. Keep
ordinary system updates current; no comprehensive CVE clearance is claimed.
Hosted CI passed on both platforms for the initial public commit and documentation revision; the maintainer confirmed the private reporting settings. This is not independent verification of report submission. No runtime change is made by this release preparation.
