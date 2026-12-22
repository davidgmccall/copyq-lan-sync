"""Offline regression checks for analyzer corrections and migration compatibility."""
import ast
import builtins
import contextlib
import io
import sys
import types
import unittest
from unittest.mock import patch
import installer
import peer
import service


class AnalyzerFixes(unittest.TestCase):
    def test_diagnostics_single_ascii_only(self):
        tree = ast.parse(installer.SOURCE.joinpath('peer.py').read_bytes())
        self.assertEqual(sum(isinstance(n, ast.FunctionDef) and n.name == 'safe_error' for n in tree.body), 1)
        for code in ('0', '23', '-9'):
            text = 'CopyQ exit status ' + code
            self.assertEqual(peer.safe_error(RuntimeError(text)), text)
        for text in ('CopyQ exit status １２', 'CopyQ exit status 2\nprivate', 'CopyQ exit status +2', 'private payload'):
            self.assertEqual(peer.safe_error(RuntimeError(text)), 'RuntimeError')
        self.assertEqual(peer.safe_error(ValueError('private')), 'ValueError')

    def test_preflight_dependency_success(self):
        tk = types.ModuleType('tkinter'); tk.Tk = type('Tk', (), {})
        qt = types.ModuleType('PyQt6.QtWidgets'); qt.QSystemTrayIcon = type('QSystemTrayIcon', (), {})
        with patch.dict(sys.modules, {'tkinter': tk, 'PyQt6.QtWidgets': qt}), patch('shutil.which', return_value='/fake/bin'), patch.object(installer.startup, 'audit') as audit, patch.object(installer.settings, 'load') as load, contextlib.redirect_stdout(io.StringIO()):
            installer.preflight()
            audit.assert_called_once(); load.assert_called_once()

    def test_preflight_missing_imports_fail(self):
        original = builtins.__import__
        for missing in ('tkinter', 'PyQt6.QtWidgets'):
            def fake_import(name, *args, **kwargs):
                if name == missing:
                    raise ImportError('missing GUI dependency')
                if name == 'PyQt6.QtWidgets':
                    return types.SimpleNamespace(QSystemTrayIcon=type('Tray', (), {}))
                return original(name, *args, **kwargs)
            with patch('builtins.__import__', side_effect=fake_import), patch.object(installer.startup, 'audit') as audit:
                with self.assertRaises(ImportError): installer.preflight()
                audit.assert_not_called()

    def test_preflight_invalid_gui_classes(self):
        with patch.dict(sys.modules, {'tkinter': types.SimpleNamespace(Tk=None), 'PyQt6.QtWidgets': types.SimpleNamespace(QSystemTrayIcon=object)}), patch.object(installer.startup, 'audit') as audit:
            with self.assertRaisesRegex(ValueError, 'GUI classes'): installer.preflight()
            audit.assert_not_called()

    def test_legacy_service_pin_and_validation(self):
        self.assertEqual(installer.LEGACY['service.py'], '434a079229959ef3cf00320cad9f456a9ffc8d0e5cdb0d3435feff64164ff04e')
        self.assertNotEqual(installer.sha(installer.SOURCE.joinpath('service.py').read_bytes()), installer.LEGACY['service.py'])
        self.assertEqual(service.UNIT, 'copyq-lan-sync.service')


if __name__ == '__main__': unittest.main(verbosity=2)
