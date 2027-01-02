#!/usr/bin/env python3
"""Render the real Tk settings window, with synthetic peers and mocked service state.
Run only with Xvfb in a disposable environment; requires Pillow with X11 support.
No clipboard, settings save, SSH or systemd calls are performed.
"""
import os
from pathlib import Path
from PIL import ImageGrab
import sys
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import gui
import service
import settings


def main():
    if len(sys.argv) != 2 or not os.environ.get('DISPLAY'):
        raise SystemExit('Usage: xvfb-run -a python3 -B docs/capture-gui.py OUTPUT_DIR')
    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    config = settings.defaults('desktop-a')
    config['peers'] = {
        'desktop-b': {'user': 'demo', 'address': '10.42.0.12', 'enabled': True},
        'studio-d': {'user': 'demo', 'address': '10.42.0.14', 'enabled': False},
    }
    with patch.object(service, 'state', return_value='active'), patch.object(service, 'applied', return_value=True), patch.object(service, 'autostart_enabled', return_value=False):
        root = tk.Tk()
        try:
            root.geometry('1020x540+0+0')
            window = gui.Window(root, 'desktop-a', config)
            window.add_peer('laptop-c','demo','10.42.0.13')
            window.ssh_results.update({'desktop-b':'SSH verified','laptop-c':'SSH verified'})
            window.refresh()
            root.update()
            def find_notebook(w):
                if isinstance(w, ttk.Notebook):
                    return w
                for child in w.winfo_children():
                    found = find_notebook(child)
                    if found is not None:
                        return found
                return None
            tabs = find_notebook(root)
            if tabs is None:
                raise RuntimeError('Notebook not found')
            for index, name in enumerate(('peers', 'preferences', 'storage')):
                tabs.select(index)
                root.update_idletasks()
                root.update()
                x, y = root.winfo_rootx(), root.winfo_rooty()
                ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()), xdisplay=os.environ['DISPLAY']).save(output / (name + '.png'))
        finally:
            root.destroy()


if __name__ == '__main__':
    main()
