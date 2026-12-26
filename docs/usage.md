# Configuration and operation

## Configure peers

Open `~/.local/bin/copyq-lan-settings`. Choose **Add peer…**, then use the inline form to enter the exact
lowercase short hostname (`hostname -s` on the destination), its non-root SSH
username, and optional private numeric IPv4 address. Leave the address blank
only if local hostname resolution works. A maximum of 32 peers is supported.
The screenshots illustrate an earlier version and use fictional addresses;
do not copy those addresses into a real configuration.

![Peers tab](screenshots/peers.png)

For each peer, compare the SSH host fingerprint with a trusted record obtained
on that machine (the **Local SSH fingerprint** control can assist). Use
**SSH key…** to authorize an existing public key through an interactive
terminal, or establish authentication yourself. Do not accept an unexpected
host key, copy private keys between hosts, or paste passwords into CopyQ.
Enter credentials in the SSH terminal only. Settings warns if no standard
local SSH key pair or agent identity is detected. If needed, explicitly create
or configure your own identity before authorization. Do not overwrite existing
keys. The GUI retests the peer when the terminal launcher exits; if the actual
terminal is still open, finish it and use Test connections again. A readiness
warning is not definitive for custom SSH configurations, and a detected key
is not proof of unattended authentication. Test connections, review the
results, and save. Configure the reverse direction on the other machine if
bidirectional sharing is desired. The application does not scan for peers.

The Send checkbox and Remove affect **outgoing delivery only**. They do not
revoke SSH access or enforce an inbound sender allowlist. To revoke trust,
remove the relevant authorized SSH key or restrict the account/network at the
OS level; review the effect on other uses of that key first.

## Preferences and tray

![Preferences tab](screenshots/preferences.png)

Text, images and files are enabled by default. These policies apply to incoming
and outgoing events. Primary selection forwarding (highlight-to-copy) is off
by default; leave it off if you only want explicit copies. File bundle limit
is 1–16 MiB; the received storage setting is 16–4096 MiB (default 256). The
16 MiB protocol maximum includes the encoded file bundle, not just raw file bytes.
Save to apply configuration; saving while active restarts synchronization.
Closing the settings window leaves the service running. If there are unsaved
changes, use the inline Save (apply and close), Discard (close without applying), or
Cancel (continue editing) controls. SIGINT/SIGTERM terminate settings without saving edits. Saving uses the normal settings-save behavior,
including reloading an active synchronization service. Opening Settings again
from the tray or application menu reuses the existing window for your Linux
user. It requests restoration and focus; your compositor may limit focus
stealing (particularly under Wayland). If using several graphical sessions
under the same user, close the settings window in the original session first.

Enable **Start synchronization automatically at graphical login** only after
CopyQ itself has working login autostart. Choose **Start / Resume** to start,
or **Pause / Stop** to stop. The independent tray remains available when paused.

| Tray color | Meaning |
|---|---|
| Green | Local synchronization service running |
| Gray | Paused / inactive |
| Amber | Starting, stopping or reloading |
| Red | Failed or unavailable |

Green does not prove that every peer is reachable or that a transfer was
applied. Open settings and use Test connections to check reachability. **Quit
synchronization and tray** stops synchronization and exits the tray process.

## Received files and storage

![Storage tab](screenshots/storage.png)

Copy explicit local regular files using the file manager, then paste the
received copies on the other computer. The application creates private bundles
under `~/.local/share/copyq-lan-sync/received`. Directories, file moves/cuts,
remote URIs and unsafe file types are rejected. Supported file symlinks are
copied as the selected name with regular target bytes, not as remote symlinks.

Use **Refresh usage** for inventory. To clean up, pause synchronization, save
retention preferences, select **Preview cleanup…**, review the candidates and
confirm only if appropriate. Do not copy, paste or edit history during cleanup.
The current clipboard and CopyQ history references are checked; scan failures
prevent removal. Retention is a minimum age, not automatic expiration. This
cleanup affects received copies, not original files or CopyQ history.

For sensitive work, pause on all affected machines. Previously synchronized
contents may remain in other machines' histories or received bundles; pausing
is not a remote erase operation.
