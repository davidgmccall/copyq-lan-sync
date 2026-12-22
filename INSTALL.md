# Standalone installation (development candidate)

This candidate is not a stable release. No external shared-storage dependency, root
installation, package-manager changes or automatic SSH authorization. Use a
normal desktop account and review the source before execution. The SHA256SUMS
manifest detects accidental modification, not malicious distribution.

## Prerequisites

- Linux graphical desktop with systemd user manager and Python 3.12+ at
  `/usr/bin/python3`, matching Tkinter and PyQt6 (including Qt Wayland support
  on Wayland), OpenSSH client and server on participating hosts, CopyQ, Bash,
  procps (`pgrep`), coreutils, and a working desktop system tray.
- CopyQ at `/usr/bin/copyq` or an executable user-owned launcher at
  `~/.local/bin/workstation-copyq` (e.g. a reviewed AppImage wrapper).
  This is the same lookup contract as the runtime, not arbitrary PATH discovery.
- Install missing dependencies using the distribution's package manager after
  reviewing its proposed changes. Debian/Ubuntu examples: `sudo apt-get install
  copyq python3-tk python3-pyqt6 qt6-wayland openssh-client openssh-server`.
  On openSUSE use `sudo zypper --non-interactive install` with the matching
  Python version's Tk and PyQt6 packages, plus `openssh`; check package names
  and solver plan before proceeding. The installer does not install packages.
  Raspberry Pi OS must provide Python 3.12+ at the system path; older releases
  are not covered by this candidate. Do not replace system Python manually.
- Start CopyQ from the intended desktop, enable its own Autostart preference,
  and verify that it is running after login. Custom login mechanisms may be
  valid but require manual review. No CopyQ settings are changed by this step.

## Install or upgrade

From the reviewed source directory in a graphical terminal:

```bash
command bash install-and-verify.bash --check
command bash install-and-verify.bash --install
```

For upgrades first close the settings window, stop synchronization and the
tray (`command systemctl --user stop copyq-lan-sync.service copyq-lan-tray.service`),
and avoid logout/login or opening the GUI while performing maintenance. The
installer refuses active/transitional services and unfamiliar existing files.
An exact legacy installation from the accepted pre-standalone baseline can be
adopted explicitly with `--install --adopt-legacy`; it must contain all expected
files and match the known legacy hashes and launchers. No generic forced
adoption. A legacy mismatch requires manual review, not deletion. Existing
settings are validated by the new parser, never rewritten by the installer.
If settings need schema migration, the GUI handles it on explicit save.

The installer copies seven modules, two user units and desktop/control
launchers to the established per-user paths. It does not start synchronization
or enable its login launcher for a new install. A tray autostart entry is
installed; an existing sync login preference is preserved. Open
`~/.local/bin/copyq-lan-settings`, add only trusted peers, test SSH host keys,
save, and select Start / Resume and login startup if desired. Use
`~/.local/bin/copyq-lan-control tray` to start the tray now. The runtime waits
for CopyQ using its existing bounded readiness loop. The installer uses a
constant CopyQ expression for its readiness audit; no history is read.

Verify with `command bash verify.bash`. Inactive services are reported, not
considered failure for a fresh or intentionally paused installation. A failed
service is an error. Reboot/login and use synthetic text, image and file
samples for live acceptance. Offline CI does not exercise real desktops.

## Rollback, repair and uninstall

Stop both user services and close settings first. Keep CopyQ running.

```bash
command bash install-and-verify.bash --rollback
command bash install-and-verify.bash --repair
command bash uninstall.bash
```

Use rollback only to restore the most recent pre-change managed-file snapshot;
rollback itself is a transaction, so a second rollback reverses it. Repair is
only for an interrupted transaction and refuses unrelated changes. Uninstall
removes only the known app files and managed launchers, and removes the two
named CopyQ hooks with the installed peer helper before removing its code.
It deliberately retains configuration, CopyQ history, received bundles, logs,
SSH keys, the original CopyQ command backup and installer transaction records.
Empty directories are retained. Hook removal does not restore unrelated CopyQ
preferences (e.g. primary-selection preference); review them manually.
No operation removes packages or changes SSH configuration. Rollback and repair
restore files, not a running desktop session: restart explicitly as desired.

Installer state and snapshots are local under
`~/.local/state/copyq-lan-sync-installer/`, mode 0700, files 0600. Do not upload
this state or place it in Git. Snapshots contain managed application code and
launchers, not clipboard content. If a file is unexpectedly modified or unsafe,
stop and review it before proceeding. No `--force` option exists. This is not
protection against another process running as the same user; keep the desktop
session quiescent during file transactions.
