# CQ8f.1 targeted security review

Scope: the CQ8e source, framed peer transport, SSH command construction,
configuration, clipboard hooks, file bundles, private storage and installer
transactions. This is a source review with focused offline regression tests,
not a penetration test or certification.

## Corrected findings

| Finding | Change |
| --- | --- |
| Deeply nested malformed JSON file metadata could raise RecursionError outside normal frame rejection | Convert the parsing failure into a fixed validation error; test malformed and subsequent valid frames. |
| A single Unix-socket receiver could be held by slow incremental reads beyond its per-read timeout | Apply a five-second absolute frame read deadline, including the end-of-frame check, retaining the two-second inactivity timeout. |
| Existing CopyQ command backup could be a symlink, hard link or readable by other users | Reject unsafe backup file type, owner, link count or permissions before proceeding. Do not alter the existing backup. |
| A received storage path could traverse a symlinked ancestor despite a private final directory | Reject symlinked storage paths before writing. |

The legacy installer retains the exact original file module hash so the
hardening change does not invalidate the explicitly authorized migration path.
No wire format or settings schema change is intended. The deadline may reject
an unusually slow local socket transfer; live acceptance must cover near-limit
file copies on the slowest supported host.

## Remaining trust boundaries and release gates

- SSH host-key checks and hostname verification protect outgoing connections
  under a trusted local SSH configuration and known-hosts database. The peer
  list is not an inbound allowlist. SSH access to the desktop account is broad;
  use only trusted peers/accounts, restrict network reachability, and revoke
  unwanted SSH credentials independently. Private IPv4 does not prove LAN isolation.
- The application shares unmarked clipboard data and file URIs supplied by
  local applications. A local application can create misleading clipboard
  events; pause sharing for sensitive work. A trusted peer can supply arbitrary
  supported payloads. There is no application-layer sender authentication or
  restricted SSH account sandbox.
- Image signature validation is not complete decoding validation. CopyQ and
  its image codecs process incoming images; maintain patched dependencies.
  Resource exhaustion, malicious images and clipboard-origin spoofing require
  further review. The deadline is per frame, not a rate limit or proof against
  denial of service by a same-user process or SSH-authorized peer.
- Private files and command backups can contain sensitive data. Never include
  them, real settings, clipboard history, private keys or logs in a repository.
  Same-user processes and privileged users remain inside the trust boundary.
- Installer recovery tests use isolated homes and simulated user services.
  Live migration and rollback and directional SSH hostname checks passed on
  five test desktops. Actual graphical login startup and near-limit live
  payload checks are not established by that exercise.
- Local static analysis and expanded coverage passed. Dependency provenance and
  version-resolved vulnerability review remain incomplete. The maintainer confirmed distribution rights and private vulnerability-reporting settings. Hosted CI with the pinned references passed on both hosting platforms for the initial public commit and the documentation revision. Actual private report submission has not been tested.

See also [security policy](../SECURITY.md) and [architecture](architecture.md).
