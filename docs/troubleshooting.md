# Troubleshooting and recovery

Run commands as the normal desktop user from a graphical terminal. Do not
share clipboard contents, private configuration, raw journals or keys when
reporting a problem. Review any diagnostic output before sharing it.

| Symptom | First check |
|---|---|
| Tray absent after login | Check desktop tray support, tray user service and login launcher. |
| Red tray or sync fails after login | Verify CopyQ is installed, running and enabled for autostart; check the selected launcher and the user service. |
| Green tray but peer receives nothing | Confirm there are no unapplied changes, use Test SSH connections, and verify both sides run, the peer is enabled, and the content type is allowed. SSH success alone does not prove clipboard delivery. |
| Works one direction | Verify reverse peer configuration and SSH authorization. |
| No SSH identity | Create or configure a local SSH identity explicitly; preserve existing keys. |
| Auth denied | Verify the username and authorize your public key on the destination. |
| Unresolved | Check hostname resolution and whether the peer is online; blank IP is supported. |
| Host key untrusted or Wrong hostname | Verify the destination address and fingerprint independently before authorizing. |
| Host key changed | Stop and independently verify the new fingerprint; never disable host-key checking. |
| Files not delivered | Use Copy, not Cut; confirm file is local, regular and within both size and quota limits. |
| Offline machine returns | Copy a fresh harmless sample; old events are not guaranteed to replay. |
| Storage full | Pause, review usage and preview cleanup; never delete unknown bundles blindly. |

## Startup checks

```bash
command pgrep -u "$(command id -u)" -x copyq
command systemctl --user is-active copyq-lan-sync.service copyq-lan-tray.service
command systemctl --user show copyq-lan-sync.service -p ActiveState -p Result -p ExecMainStatus
command bash install-and-verify.bash --check
command bash verify.bash
```

Run the last two commands from the reviewed source directory. If CopyQ is
missing from PATH, check the executable `~/.local/bin/workstation-copyq`
wrapper or `/usr/bin/copyq`. Enable CopyQ's own login startup and verify it
responds, then use Start / Resume in settings. Static user units are intentional;
do not force `systemctl enable` or globally change graphical targets. The
runtime has a bounded readiness wait, not an indefinite restart loop.

The user services log to `~/.logs/copyq-lan-sync-<host>-peer.log` and
`~/.logs/copyq-lan-sync-<host>-tray.log`; settings actions have a separate
host-specific log. Logs are designed to avoid content, but can identify peers
and contain operational metadata. Do not enable verbose clipboard or SSH
tracing when handling secrets.

## Managed installation maintenance

See [INSTALL.md](../INSTALL.md) for the precise workflow. Close settings and
stop both services before upgrade, rollback, repair or uninstall. Keep CopyQ
running; avoid login/logout or launching the GUI during the transaction.

```bash
command systemctl --user stop copyq-lan-sync.service copyq-lan-tray.service
```

Choose **one** appropriate command: `--rollback` restores the most recent
snapshot, `--repair` handles interrupted transactions, and `uninstall.bash`
removes managed application files and named hooks. They preserve private
configuration, history, received bundles, logs and SSH keys. Do not run them
in sequence as a troubleshooting ritual. No force option is provided.

Backup private settings, needed received copies and CopyQ history using
trusted local/encrypted storage according to your desktop's backup policy.
Keep installer transaction records private and retain the matching source
release. Do not place personal state or keys in Git. If the installer reports
an unknown/modified file, preserve it and investigate before retrying.

For acceptance, reboot and check CopyQ and both services; use harmless text,
image and file samples in both directions, pause/resume, offline/reconnect,
no repeat loops and history persistence. The offline tests do not replace
these checks.
