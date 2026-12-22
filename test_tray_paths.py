"""Deterministic tray controller tests; Qt painting and platform integration are mocked."""
import sys
import types
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch
import tray, service, peer

class Signal:
    def connect(self, callback): self.callback=callback
    def emit(self,*args): return self.callback(*args)

class Action:
    def __init__(self,title): self.title=title; self.enabled=True; self.triggered=Signal()
    def setEnabled(self,value): self.enabled=value
    def isEnabled(self): return self.enabled
    def text(self): return self.title
    def setText(self,title): self.title=title

class Menu:
    def __init__(self): self.items=[]
    def addAction(self,title): a=Action(title); self.items.append(a); return a
    def addSeparator(self): pass
    def actions(self): return self.items

class Pool:
    def __init__(self): self.tasks=[]; self.shutdown=Mock()
    def submit(self,fn,*args):
        f=Future(); self.tasks.append((fn,args,f)); return f
    def complete(self,value=None,error=None):
        f=self.tasks[-1][2]
        if error: f.set_exception(error)
        else: f.set_result(value)

class TrayPaths(unittest.TestCase):
    def run_tray(self,args,scenario=None):
        app=MagicMock(); menu=Menu(); icon=MagicMock(); icon.icon.return_value.isNull.return_value=False; icon.activated=Signal(); timer=MagicMock(); timer.timeout=Signal(); pool=Pool()
        tray_type=Mock(return_value=icon); tray_type.ActivationReason.Trigger=1; tray_type.isSystemTrayAvailable.return_value=False
        qt=MagicMock(); painter=MagicMock(); painter.RenderHint.Antialiasing=1
        core=types.ModuleType('PyQt6.QtCore'); core.QTimer=Mock(return_value=timer); core.Qt=qt
        gui=types.ModuleType('PyQt6.QtGui'); gui.QIcon=Mock(); gui.QPixmap=Mock(); gui.QPainter=painter; gui.QColor=Mock(); gui.QPen=Mock()
        widgets=types.ModuleType('PyQt6.QtWidgets'); widgets.QApplication=Mock(return_value=app); widgets.QSystemTrayIcon=tray_type; widgets.QMenu=Mock(return_value=menu)
        if scenario: app.exec.side_effect=lambda: scenario(app,menu,icon,timer,pool)
        with patch.dict(sys.modules,{'PyQt6':types.ModuleType('PyQt6'),'PyQt6.QtCore':core,'PyQt6.QtGui':gui,'PyQt6.QtWidgets':widgets}), patch.object(sys,'argv',['tray.py',*args]), patch.object(tray,'ThreadPoolExecutor',return_value=pool), patch.object(tray.signal,'signal'), patch.object(peer,'log') as log, patch.object(tray,'open_settings',side_effect=[None,OSError()]) as launch:
            rc=tray.main()
            return rc, app, menu, icon, timer, pool, log, launch
    def test_self_test_and_invalid_args(self):
        rc,*_=self.run_tray(['--self-test']); self.assertEqual(rc,0)
        rc,*_=self.run_tray(['--invalid']); self.assertEqual(rc,2)
    def test_actions_failure_retry_and_quit(self):
        def scenario(app,menu,icon,timer,pool):
            status,configure,start,stop,quit_action=menu.items
            tick=timer.timeout.emit
            self.assertEqual(pool.tasks[-1][:2],(service.state,()))
            tick(); self.assertEqual(len(pool.tasks),1)
            pool.complete('inactive'); tick(); self.assertTrue(start.enabled); self.assertFalse(stop.enabled)
            configure.triggered.emit(); icon.activated.emit(1); icon.activated.emit(2)
            start.triggered.emit(); self.assertFalse(start.enabled); self.assertFalse(quit_action.enabled); n=len(pool.tasks)
            start.triggered.emit(); self.assertEqual(len(pool.tasks),n); self.assertEqual(pool.tasks[-1][:2],(tray.control,('start',)))
            pool.complete(error=RuntimeError('synthetic failure')); tick(); self.assertIn('Unavailable',status.text())
            pool.complete('active'); tick(); self.assertTrue(stop.enabled)
            stop.triggered.emit(); pool.complete(); tick(); self.assertIn('Stopping',status.text())
            pool.complete('inactive'); tick(); start.triggered.emit(); pool.complete(); tick(); self.assertIn('Starting',status.text())
            pool.complete('active'); tick(); quit_action.triggered.emit(); pool.complete(); tick(); app.quit.assert_called_once(); return 0
        rc,app,menu,icon,timer,pool,log,launch=self.run_tray([],scenario)
        self.assertEqual(rc,0); self.assertEqual(launch.call_count,2); self.assertTrue(any('action failed' in a.args[0] for a in log.call_args_list)); self.assertTrue(any('launcher unavailable' in a.args[0] for a in log.call_args_list)); timer.stop.assert_called_once(); pool.shutdown.assert_called_once_with(wait=False,cancel_futures=True)
    def test_settings_launcher(self):
        with patch.object(tray.Path,'home',return_value=Path('/fixture')), patch.object(tray.subprocess,'Popen') as popen:
            tray.open_settings(); self.assertEqual(popen.call_args.args[0],['/fixture/.local/bin/copyq-lan-settings']); self.assertTrue(popen.call_args.kwargs['start_new_session'])

if __name__=='__main__': unittest.main(verbosity=2)
