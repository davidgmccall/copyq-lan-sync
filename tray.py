"""Independent Qt tray control. Never accesses clipboard data."""
import os
from pathlib import Path
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parent))
import service
import peer


def view(state):
    return {
        'active': ('Running', '#248849', False, True),
        'activating': ('Starting', '#d39821', False, True),
        'deactivating': ('Stopping', '#d39821', False, False),
        'reloading': ('Reloading', '#d39821', False, True),
        'inactive': ('Paused', '#777777', True, False),
        'failed': ('Failed', '#bb3333', True, False),
    }.get(state, ('Unavailable', '#bb3333', False, False))


def control(verb):
    service.action(verb)


def open_settings():
    subprocess.Popen([str(Path.home()/'.local/bin/copyq-lan-settings')],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def main():
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
    from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
    app = QApplication([sys.argv[0]])
    app.setApplicationName('CopyQ LAN Sync')
    app.setQuitOnLastWindowClosed(False)
    tray = QSystemTrayIcon()
    menu = QMenu()
    status = menu.addAction('Checking synchronization…'); status.setEnabled(False)
    menu.addSeparator()
    configure = menu.addAction('Open settings…')
    start = menu.addAction('Start / Resume')
    stop = menu.addAction('Pause / Stop')
    menu.addSeparator()
    quit_action = menu.addAction('Quit synchronization and tray')
    tray.setContextMenu(menu)
    pool = ThreadPoolExecutor(max_workers=1)
    future = None
    operation = None
    state = 'unavailable'
    closed = False

    def render():
        title, color, can_start, can_stop = view(state)
        busy = operation is not None
        status.setText('CopyQ LAN Sync: '+title)
        tray.setToolTip('CopyQ LAN Sync — '+title)
        start.setEnabled(can_start and not busy)
        stop.setEnabled(can_stop and not busy)
        quit_action.setEnabled(not busy)
        # Draw an unmistakable two-arrow icon, independent of icon themes.
        pix = QPixmap(48,48); pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor(color)); painter.drawEllipse(2,2,44,44)
        pen = QPen(QColor('white')); pen.setWidth(4); pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        for x1,y1,x2,y2 in [(12,17,35,17),(29,11,35,17),(29,23,35,17),(36,31,13,31),(19,25,13,31),(19,37,13,31)]:
            painter.drawLine(x1,y1,x2,y2)
        painter.end(); tray.setIcon(QIcon(pix))

    def show_settings():
        try: open_settings()
        except OSError: peer.log('WARN: settings launcher unavailable')

    def request(verb, quitting=False):
        nonlocal operation, future
        if operation is not None: return
        operation = (verb, quitting)
        # Serialize service calls; never block the desktop event loop.
        future = pool.submit(control, verb)
        render()

    def tick():
        nonlocal future, operation, state, closed
        if future is not None and not future.done(): return
        if future is not None:
            try:
                result = future.result()
                if operation:
                    if operation[1]:
                        closed = True; tray.hide(); app.quit(); return
                    state = 'activating' if operation[0]=='start' else 'deactivating'
                else:
                    state = result
            except Exception:
                state = 'unavailable'; peer.log('WARN: tray service action failed')
            operation = None; future = None; render()
        if not closed:
            future = pool.submit(service.state)

    configure.triggered.connect(show_settings)
    start.triggered.connect(lambda: request('start'))
    stop.triggered.connect(lambda: request('stop'))
    quit_action.triggered.connect(lambda: request('stop', True))
    tray.activated.connect(lambda reason: show_settings() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    render()
    if sys.argv[1:] == ['--self-test']:
        assert menu.actions()[-1].text() == 'Quit synchronization and tray'
        assert not tray.icon().isNull(); assert not start.isEnabled()
        pool.shutdown(wait=False); return 0
    if sys.argv[1:]: return 2
    if not QSystemTrayIcon.isSystemTrayAvailable():
        peer.log('WARN: system tray not yet available; settings remain accessible from applications menu')
    tray.show()
    timer = QTimer(); timer.timeout.connect(tick); timer.start(1000)
    tick()
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    try: return app.exec()
    finally: timer.stop(); tray.hide(); pool.shutdown(wait=False,cancel_futures=True)

if __name__=='__main__':
    os.umask(0o077)
    try: sys.exit(main())
    except ImportError: peer.log('STOP: Qt6 Python bindings unavailable'); sys.exit(1)
