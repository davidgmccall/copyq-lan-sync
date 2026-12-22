# Architecture

## Direct mesh

Every participating computer is a peer. Configure each desired outgoing link
explicitly and establish authenticated SSH access in that direction. There is
no relay: data received from another peer is not forwarded to the rest of the mesh.

```mermaid
flowchart LR
    A[Desktop A] <-->|SSH| B[Desktop B]
    A <-->|SSH| C[Laptop C]
    B <-->|SSH| C
```

The diagram represents a fully configured three-peer example, not automatic
discovery. A reachable private IPv4 address does not necessarily mean the
same physical LAN; VPNs and routed networks may also expose private addresses.
Use trusted network policy in addition to application checks.

## Clipboard event flow

```mermaid
flowchart TD
    A[CopyQ automatic command] --> B[Local event helper]
    B --> C[Private Unix socket]
    C --> D[Local peer agent and bounded queues]
    D -->|Framed stdin over SSH| E[Remote receive helper]
    E --> F[Remote private Unix socket]
    F --> G[Remote peer agent]
    G --> H[Remote CopyQ clipboard and history]
    I[Settings GUI] --> J[Private configuration]
    J --> D
    K[Tray controls] --> L[User service manager]
    L --> D
```

CopyQ supplies the event's content, not a separate poll of the live clipboard.
The hook filters supported formats and marked secret/hidden/owned events.
The peer agent validates the frame and applies local policy, sending with
strict SSH host-key checking and an expected short hostname check. Remote
clipboard events are not intentionally rebroadcast. The local socket is
per-user and private. Only the existing OpenSSH service listens on TCP.

There are bounded queues per peer and a 16 MiB protocol maximum. Offline or
slow peers can miss events; newer events can replace queued events. There is
no persistent delivery queue or conflict-free shared history. An SSH success
means the event was accepted for processing, not that a user has pasted it
or that application of the clipboard succeeded. File data is copied in private
bundles and subject to size and storage quotas. Neither the tray nor the
settings GUI is a relay or clipboard server.

## Modules

| Module | Responsibility |
|---|---|
| `peer.py` | Event filtering, framing, direct SSH, Unix sockets, queues |
| `filesync.py` | File URI parsing, safe bundling and received copies |
| `settings.py` | Private per-host configuration and validation |
| `service.py` | Graphical session environment, user service and startup control |
| `gui.py` | Peer setup, preferences, connection tests and storage controls |
| `storage.py` | Inventory and explicitly approved cleanup |
| `tray.py` | Independent Qt tray and service actions |
| `installer.py`, `startup.py` | Managed-file transactions and prerequisite checks |
