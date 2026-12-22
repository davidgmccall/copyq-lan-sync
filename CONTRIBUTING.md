# Contributing

Use synthetic peer names, addresses and data only. Never commit local settings,
received files, SSH credentials, real host inventories, clipboard history or
logs. Review changes before staging files. Keep the runtime independent of any
personal deployment environment.

Run `command bash test.bash --strict` with the dependencies listed in
[ci/README.md](ci/README.md). Use `--coverage` for Python line/branch reporting.
The runner uses isolated homes and mock data; do not run real clipboard tests
against an unsuspecting desktop. Add negative and boundary tests with behavior
changes. Document any missing live acceptance.

The source manifest is intentionally maintained as an explicit inventory.
After reviewing the delta, update `SHA256SUMS` with SHA-256 hashes of all
intended source files except itself (never include `.git`, generated reports,
private files or caches); run `command sha256sum --strict -c SHA256SUMS` and
rerun the offline suite. Avoid indiscriminate directory-wide staging or hashing.
Keep both hosted CI definitions consistent with the shared entry point.

Report bugs with the tested revision, Linux distribution, desktop, Python and
CopyQ versions, expected/observed behavior, and synthetic reproduction steps.
For security problems follow [SECURITY.md](SECURITY.md).

Screenshots in [docs/screenshots](docs/screenshots) are actual Tk windows with
synthetic settings and mocked service state. To regenerate, use a disposable
Xvfb display and isolated HOME with Tkinter and Pillow (X11 support):

```bash
scratch=$(command mktemp -d)
command mkdir -m 700 "$scratch/home"
HOME="$scratch/home" XDG_CONFIG_HOME="$scratch/config" \
    XDG_DATA_HOME="$scratch/data" XDG_RUNTIME_DIR="$scratch/runtime" \
    command env -u DBUS_SESSION_BUS_ADDRESS -u SSH_AUTH_SOCK -u WAYLAND_DISPLAY \
    xvfb-run -a -s '-screen 0 1280x800x24' python3 -B docs/capture-gui.py "$scratch/screenshots"
```

Inspect the generated PNGs, copy only approved images into the documentation,
and remove the disposable directory when finished. No live service actions
or actual clipboard capture are needed. Pillow is a documentation-only tool,
not a new runtime or CI requirement.
