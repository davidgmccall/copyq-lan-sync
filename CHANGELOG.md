# Changelog

## 1.0.3

- Keep an always-visible amber unapplied-settings banner and highlighted Save & Apply action above every settings tab. Track edits immediately, including peer additions/removals, disabled peers, preferences and invalid values.
- Distinguish SSH authentication from configuration application and actual clipboard delivery. A successful SSH test does not save or activate edits. Starting synchronization requires explicit saving of outstanding edits.
- Wait for a running service restart to finish and independently check its private systemd-invocation configuration receipt. Retain a prominent retry warning if confirmation fails; saving while paused does not start sync.
- Preserve existing private settings, clipboard history and SSH trust. Add isolated GUI and service-receipt regression tests.

## 1.0.2

- Add peers and confirm unsaved settings inline, avoiding hidden modal dialogs
  on Wayland desktops. SIGINT and SIGTERM terminate the settings process;
  unsaved edits are discarded on signal termination.
- Report missing standard local SSH identities during installer preflight and
  in settings. Existing keys are preserved; key generation and authorization
  remain explicit user actions.
- Recheck SSH authorization after the terminal launcher exits; distinguish
  unresolved addresses, untrusted host keys, authentication failures, wrong
  hostnames and timeouts without logging raw remote stderr.
- Keep the existing peer resolver, SSH host verification and synchronization
  protocol unchanged. Add the new regression suites to the shared CI runner.

## 1.0.1

- Confirm unsaved settings on close, with Save, Discard and Cancel choices.
  Invalid input remains editable; closing does not stop synchronization.
- Make headless GUI regression startup explicit and time-bounded; keep the
  isolated X server authenticated and reap it on exit.

## 1.0.0

- Direct SSH-based peer clipboard synchronization, text/image/file policies,
  peer settings GUI, tray controls and manual storage cleanup.
- Generalized private IPv4 peer configuration; no personal defaults or
  preconfigured peers. Existing version-1 configuration remains readable.
- Shared offline test runner and GitHub Actions/GitLab CI definitions.
- Per-user managed installer, legacy adoption, upgrade, rollback, repair and
  uninstall with private-data preservation.
- Public-facing documentation, architecture, synthetic GUI screenshots,
  reporting templates and GPL-3.0-or-later license.

- Hardened socket frame deadlines, nested file metadata rejection, private
  command backup validation and received-storage path checks.

- Removed unused imports and shadowed diagnostic code; preserve GUI dependency
  validation and exact legacy service migration compatibility.

- Reuse a single settings window per Linux user, including repeated tray or
  application-menu launches; request window restoration and focus.

The standalone installer and corrected settings window passed local regression
testing and a five-desktop deployment exercise, including legacy adoption,
rollback and reinstallation. All 20 directional SSH hostname probes passed
after a retest; users reported normal functionality. Actual graphical login
startup and exhaustive payload tests remain separate from these probes.
The initial public commit passed hosted regression jobs on Ubuntu 24.04 and Debian Trixie on GitHub and GitLab, with 82% combined Python line/branch coverage. The documentation revision also passed hosted CI on both platforms. Comprehensive dependency vulnerability review remains outstanding.

- Added CI status and coverage badges and documented private vulnerability reporting routes.
