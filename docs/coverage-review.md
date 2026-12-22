# CQ8f.2 offline coverage review

The same ten Python production modules were measured using Coverage.py 7.13.3,
Python 3.13.5, the same branch-aware configuration and isolated test homes.
All prior 159 cases pass, and 25 new Python tests pass (184 cases total,
including 31 mocked JavaScript cases). No runtime or installer code changed.

| Module | Baseline | Expanded |
|---|---:|---:|
| filesync.py | 88% | 88% |
| gui.py | 63% | 63% |
| installer.py | 76% | 87% |
| live.py | 53% | 93% |
| peer.py | 70% | 75% |
| service.py | 65% | 95% |
| settings.py | 94% | 94% |
| startup.py | 62% | 94% |
| storage.py | 85% | 85% |
| tray.py | 14% | 95% |
| **Combined** | **69%** | **82%** |

The new cases exercise service readiness, timeout and dispatch; autostart
visibility and override rules; installer dispatch and failure reporting;
live-audit state checks; peer command input and routing; tray menu operations,
busy state, recovery, launch failures and shutdown. The Qt tray tests use
controlled widget, timer and executor doubles, not actual PyQt6 rendering or
a working system tray. Existing Tk tests still run in Xvfb. SSH, CopyQ and
systemd operations are mocked in the new suites; no live clipboard is read.
Coverage percentages describe executed Python paths, not production reliability,
security assurance or JavaScript coverage. The GUI and peer receiver lifecycle
remain significant uncovered areas. Subsequent standalone migration and SSH checks passed on five test desktops;
actual login startup and hosted CI remain pending. CQ8f.2 met the 80% goal locally. CQ8f.3 adds an 80% coverage-mode gate;
the hosted matrix still needs to confirm it.
