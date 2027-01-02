# Security and privacy

## Status and trust boundary

Version 1.0.0 is the initial public release version. A targeted source review and offline hardening tests have been completed; a limited five-desktop migration and connectivity exercise has passed. Independent review, comprehensive dependency vulnerability review and actual login startup verification remain pending. Versions 1.0.2 and 1.0.3 improve settings usability, SSH readiness diagnostics and explicit application verification; the security limitations above still apply. Identity readiness is a metadata/agent check, not proof of valid or unattended authentication. No automatic key generation or authorization is performed. Vulnerability reports are welcome; no fixed support period or response time is promised. Use only trusted Linux accounts and machines. Clipboard
sharing inherently extends the confidentiality boundary to every authorized
recipient and its clipboard/history storage.

Transfers use authenticated, encrypted SSH with strict host-key checking,
expected destination short-hostname verification and restricted connection
options. The current implementation accepts only RFC1918 IPv4 destinations
(with additional conservative host-address restrictions), but private IPv4
is not proof of LAN isolation. Use firewall and SSH account policies to
restrict access. No new network listener or automatic peer discovery is used.

**An outgoing peer list is not an inbound authentication policy.** A remote
account with SSH access as the local desktop user may invoke the receive
helper or access other local user files. A same-user process is also inside
the trust boundary. Disabling or removing a peer does not revoke SSH keys.
SSH authorization must be administered independently. This project does not
provide end-to-end encrypted history, isolation against malicious trusted
peers, a restricted SSH account sandbox, or a guarantee of sender identity
beyond the OS/SSH trust model.

## Data handling

- Clipboard payloads are transmitted as framed input, not command-line arguments.
  Logging is designed to omit payloads; metadata such as peer addresses and
  operational outcomes may appear. No absolute claim of secret safety is made.
- Marked hidden/secret/owned events are skipped, but other applications may not
  mark secrets. Pause synchronization before copying credentials, tokens or
  other confidential data. Never paste SSH passwords into the shared clipboard.
- Each account owns private settings, received bundles, logs and installer
  records. The GUI does not intentionally store SSH passwords or private keys.
  CopyQ history and received files can persist after pause/uninstall.
- Supported file events are bounded and validated; received files are never
  automatically executed by this application. Treat pasted/downloaded files
  as untrusted, including files from familiar peers. No antivirus is included.
- The checksum manifest detects source changes relative to a trusted expected
  hash; it is not a signature or proof of publisher identity. Review source,
  distribution provenance and system dependencies before installation.

## Reporting

Do not post credentials, exploit payloads containing personal data, private
network details, clipboard contents or unredacted logs in public issues.
Report vulnerabilities privately through the [GitHub security advisories page](https://github.com/davidgmccall/copyq-lan-sync/security/advisories) using **Report a vulnerability**. This is the preferred reporting channel for both mirrors. If the form is unavailable, a [GitLab confidential issue](https://gitlab.com/davidgmccall-group/copyq-lan-sync/-/issues/new) is an alternative only if you explicitly select **Confidential** before submitting and confirm the visibility. Do not attach sensitive files to a GitLab issue: uploads in public projects can be accessible by URL even when the issue is confidential. Otherwise open a minimal public issue asking for a private contact method, without reproduction details.

Include the affected version or commit, a synthetic reproduction, impact and relevant redacted diagnostics. Please coordinate disclosure with the maintainer and avoid posting sensitive details publicly before remediation. No guaranteed response time is promised. The maintainer confirmed configuration of private vulnerability reporting; actual report submission has not been tested.

See [security review](docs/security-review.md) for the hardening changes,
remaining risks and release gates.
