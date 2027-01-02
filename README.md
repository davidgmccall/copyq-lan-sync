# CopyQ LAN Sync

[![GitHub Actions](https://github.com/davidgmccall/copyq-lan-sync/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/davidgmccall/copyq-lan-sync/actions/workflows/ci.yml)
[![GitLab pipeline](https://gitlab.com/davidgmccall-group/copyq-lan-sync/badges/main/pipeline.svg)](https://gitlab.com/davidgmccall-group/copyq-lan-sync/-/pipelines)
[![GitLab coverage](https://gitlab.com/davidgmccall-group/copyq-lan-sync/badges/main/coverage.svg)](https://gitlab.com/davidgmccall-group/copyq-lan-sync/-/pipelines)

**Share clipboard text, images and copied files between trusted Linux desktops.**

CopyQ LAN Sync is a companion to [CopyQ](https://github.com/hluk/CopyQ). It uses direct, authenticated SSH connections instead of a central clipboard server or cloud account. A settings window and independent system tray control let you select peers, configure content types, and pause synchronization.

> **Version 1.0.3:** Explicit Save & Apply with persistent unsaved warnings, SSH-only test status, and verified running-service configuration. SSH authentication alone does not confirm clipboard delivery. The original 1.0.0 acceptance evidence follows; current hosted CI and live acceptance are separate release gates.
>
> **Version 1.0.0:** The offline regression suite and a five-desktop migration/rollback acceptance have passed. Hosted regression jobs passed on Ubuntu 24.04 and Debian Trixie on both GitHub and GitLab, with 82% combined Python line/branch coverage. Comprehensive dependency vulnerability review and actual graphical login startup verification remain outstanding. See the [security policy](SECURITY.md) for limitations.

![Peer settings with synthetic computers](docs/screenshots/peers.png)

*Actual application window rendered in an isolated X11 test display with fictional peers, simulated service/SSH status, and an unapplied peer. Appearance varies by desktop theme.*

## Features

- Direct bidirectional sharing when both machines configure and authorize one another.
- Text, PNG/JPEG images, and explicit copies of local regular files. File moves, directory copies and remote file URIs are not supported.
- Per-peer outgoing selection; text, image and file policies apply to both directions.
- Automatic delivery of new events when an offline peer returns; bounded queues, no durable offline backlog or guaranteed delivery.
- Manual storage usage, cleanup preview and retention settings; no automatic deletion of received copies.
- Per-user settings, SSH host-key checking, expected remote hostname checks, and local Unix sockets. No additional listening TCP service.

## Requirements

Linux graphical session, systemd user services, CopyQ with its own login startup, OpenSSH client/server, Python 3.12+ at `/usr/bin/python3`, Tkinter, PyQt6, Bash, procps and coreutils. A compatible system tray is needed for tray controls. Use a native `/usr/bin/copyq` or an executable, user-owned `~/.local/bin/workstation-copyq` wrapper for an AppImage.

See [installation and prerequisites](INSTALL.md) and [platform notes](docs/platforms.md) before installing. Standalone migration was exercised on Debian-family and openSUSE desktops, including ARM64. This is limited field testing, not certification of all platform combinations or a fresh login test.

## Quick start

From an independently reviewed source directory, in your graphical session:

```bash
command bash install-and-verify.bash --check
command bash install-and-verify.bash --install
command bash verify.bash
```

For an existing installation, read the upgrade/adoption instructions first; do not run these commands over a running application. The installer does not install OS packages or automatically start synchronization. On a new installation, the peer list starts empty.

Open `~/.local/bin/copyq-lan-settings`, add trusted peers, verify their SSH host fingerprints independently, establish key authentication, use **Test SSH connections**, click **Save & Apply**, then choose **Start / Resume**. A verified SSH test is not an active synchronization connection; copy a harmless sample in each direction to verify delivery. Repeat on each participating machine. Enable the LAN synchronization login option only after successful testing, and enable CopyQ's own autostart separately. The tray can be started with `~/.local/bin/copyq-lan-control tray`.

## Documentation

| Guide | Contents |
|---|---|
| [Installation](INSTALL.md) | Prerequisites, install, upgrade, rollback, repair, uninstall |
| [Platforms](docs/platforms.md) | Debian, Ubuntu, Raspberry Pi OS and openSUSE considerations |
| [Configuration and operation](docs/usage.md) | SSH authorization, peers, tray, preferences and storage |
| [Architecture](docs/architecture.md) | Topology, event flow and delivery limits |
| [Troubleshooting](docs/troubleshooting.md) | Startup, connectivity, file transfers and recovery |
| [Security and privacy](SECURITY.md) | Trust model, limitations, safe reporting |
| [Contributing](CONTRIBUTING.md) | Local tests, CI, review and manifests |
| [Changelog](CHANGELOG.md) | Release history |

## Testing and license

`command bash test.bash --strict` runs the required offline tests. `command bash test.bash --coverage` additionally produces Python coverage reports. See [CI](ci/README.md). Offline fixtures do not prove live SSH, CopyQ or desktop behavior.

[GPL-3.0-or-later](LICENSE) applies to the original project code and documentation; see [copyright and licensing notice](COPYRIGHT). Separately installed dependencies retain their own licenses. See [dependency and licensing review](docs/dependency-review.md). This project is not an official CopyQ distribution.
