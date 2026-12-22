# Platform notes

The application requires a graphical Linux login, the systemd user manager,
Python 3.12+ at `/usr/bin/python3`, matching Tkinter/PyQt6, CopyQ and OpenSSH.
The installer checks prerequisites; it never invokes sudo or a package manager.
Check `INSTALL.md` for the exact executable lookup and install procedure.

| Platform | Preparation and scope |
|---|---|
| Debian | A release with system Python 3.12+ (such as trixie). Debian trixie is a configured CI target. |
| Ubuntu | A release with system Python 3.12+ (such as 24.04 LTS). Ubuntu 24.04 is a configured CI target. |
| Raspberry Pi OS | Use an edition with a compatible system Python, graphical desktop, CopyQ and Qt bindings for the installed architecture. Standalone migration was exercised on Raspberry Pi ARM64; fresh-install and login behavior need separate verification. |
| openSUSE | Tumbleweed with matching system Python/Tk/Qt packages. Native CopyQ or the supported user-owned AppImage wrapper. Standalone migration was exercised on Tumbleweed; fresh-install and login behavior need separate verification. |

On Debian-family systems, review package availability and the proposed changes
before installing, for example:

```bash
command apt-cache policy copyq python3-tk python3-pyqt6 qt6-wayland openssh-client openssh-server
command sudo apt-get install copyq python3-tk python3-pyqt6 qt6-wayland openssh-client openssh-server
```

On openSUSE, inspect packages for the current system Python; package names may
vary by snapshot. Do not replace system Python or force a solver decision.
Use noninteractive zypper commands, review the dry run and then install only
selected missing packages. Example for the SSH dependency (if needed):

```bash
command zypper --non-interactive search -s copyq
command zypper --non-interactive search -s python3
command sudo zypper --non-interactive install --dry-run openssh
command sudo zypper --non-interactive install openssh
```

The searches are illustrative, not a complete verified openSUSE package list.
Install the matching Tk and PyQt6 packages and Qt Wayland integration as needed.
For an AppImage, review the upstream download and verify its provenance; place
it outside Downloads in a persistent user directory, and provide the reviewed
`~/.local/bin/workstation-copyq` executable wrapper. The runtime and installer
use this wrapper in preference to `/usr/bin/copyq` when it exists.

## Desktop preparation

Enable CopyQ's own autostart, log out/in and verify that CopyQ runs. The LAN
sync launcher is separate. KDE and Labwc can differ in how graphical targets
are managed; do not enable systemd lingering or globally alter session targets
just to run this application. Keep the SSH service limited to trusted networks
and accounts. Verify text/image/file behavior on the actual desktop and file
manager; Xvfb fixtures cannot certify Wayland integration.
