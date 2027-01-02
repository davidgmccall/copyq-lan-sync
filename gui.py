#!/usr/bin/env python3
"""CQ4a desktop settings and independent user service controller."""
import datetime
import errno
import os
from pathlib import Path
import queue
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

sys.path.insert(0, str(Path(__file__).resolve().parent))
import peer
import settings
import service
import storage

PYTHON = '/usr/bin/python3'
HERE = Path(__file__).resolve().parent


def authorization_args(host, user, ip):
    settings.hostname(host)
    if user == 'root':
        raise ValueError('Use a non-root SSH account')
    user, ip = peer.endpoint(user, ip)
    args = peer.ssh_args(user, ip, remote='hostname -s')
    # Use the same connection policy except permit interactive authentication.
    opts = args[1:args.index('--')]
    opts = ['BatchMode=no' if x=='BatchMode=yes' else x for x in opts]
    # ssh-copy-id accepts -o options and -p/-i, not ssh's -T or -4 switches.
    opts = [x for x in opts if x not in ('-T','-4')]
    return ['ssh-copy-id','-o','AddressFamily=inet',*opts,user+'@'+ip]


def terminal_args(command):
    if shutil.which('konsole'):
        return ['konsole','--nofork','-e',*command]
    if shutil.which('xterm'):
        return ['xterm','-e',*command]
    if shutil.which('x-terminal-emulator'):
        return ['x-terminal-emulator','-e',*command]
    raise ValueError('No supported terminal emulator found')


def audit(message):
    # Only call with validated host identity or fixed status messages; never input or terminal output.
    try:
        local = peer.socket.gethostname().split('.')[0]
        settings.hostname(local)
        path = Path.home()/'.logs'/('copyq-lan-sync-'+local+'-settings.log')
        path.parent.mkdir(mode=0o700,exist_ok=True)
        fd = os.open(path,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'a') as f:
            f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+' '+message+'\n')
    except (OSError, ValueError):
        pass


def authorize(host,user,ip):
    args = authorization_args(host,user,ip)
    print('SSH key setup for '+host+' ('+user+'@'+ip+')')
    print('Verify any new SSH host fingerprint on the destination before accepting it.')
    print('Type passwords at the terminal prompt; do not copy passwords to the clipboard.')
    print('This adds your existing public key. It does not store a password.')
    try:
        strict = peer.ssh_args(user,ip,remote='hostname -s')
        interactive = [{'BatchMode=yes':'BatchMode=no','StrictHostKeyChecking=yes':'StrictHostKeyChecking=ask'}.get(a,a) for a in strict]
        audit('RUN: interactive SSH hostname check '+host)
        login = subprocess.run(interactive,stdout=subprocess.PIPE)
        if login.returncode or login.stdout.strip()!=host.encode('ascii'):
            print('WARN: login or hostname verification failed. No key was installed.')
            audit('WARN: SSH hostname verification failed '+host)
        else:
            audit('RUN: ssh-copy-id '+host)
            rc = subprocess.call(args)
            if rc == 0:
                p = subprocess.run(strict,capture_output=True,timeout=10)
                result='PASS: authenticated to expected peer' if p.returncode==0 and p.stdout.strip()==host.encode() else 'WARN: authentication or hostname check failed'
                print(result); audit(result+' '+host)
            else:
                print('SSH key setup did not complete.'); audit('WARN: ssh-copy-id failed '+host)
    except (OSError,subprocess.TimeoutExpired):
        print('SSH key setup or connection test failed.'); audit('WARN: SSH key setup failed '+host)
    input('Press Enter to close this terminal.')


def connection_label(result):
    if result.startswith('PASS:'): return 'SSH verified'
    if 'unresolved;' in result: return 'Unresolved'
    if 'host key not verified' in result: return 'Host key untrusted'
    if 'authentication denied' in result: return 'Auth denied'
    if 'hostname mismatch' in result: return 'Wrong hostname'
    if 'connection timed out' in result: return 'SSH timed out'
    return 'SSH not verified'


class Window:
    def __init__(self, root, local, config):
        self.root, self.local = root, local
        self.auth_proc = None
        self.auth_peer = None
        self.busy = False
        self.closing = False
        self.results = queue.Queue()
        self.entries = {}; self.controls = []; self.statuses = {}; self.row_controls = []
        self.ssh_results = {}; self.status_labels = {}; self.apply_failed = False
        self.applied_config = config; self.confirmed = False
        self.applying = False
        root.title('CopyQ LAN Sync — '+local)
        root.minsize(850, 470)
        root.columnconfigure(0, weight=1)
        outer = ttk.Frame(root,padding=12); outer.grid(sticky='nsew'); outer.columnconfigure(0,weight=1)
        ttk.Label(outer,text='CopyQ LAN Sync',font=('TkDefaultFont',18,'bold')).grid(sticky='w')
        ttk.Label(outer,text='Local computer: '+local+'  •  Direct SSH  •  No central server').grid(sticky='w',pady=(2,6))
        # The primary action sits above every tab, not below a scrolling form.
        notice=ttk.Frame(outer); notice.grid(sticky='ew',pady=(0,6)); notice.columnconfigure(0,weight=1)
        self.save_notice=tk.Label(notice, text='', anchor='w', justify='left',
                                  font=('TkDefaultFont', 10, 'bold'), padx=8, pady=6, wraplength=630)
        self.save_notice.grid(row=0,column=0,sticky='nsew',padx=(0,8))
        self.save_notice.bind('<Configure>',lambda e:self.save_notice.configure(wraplength=max(120,e.width-16)))
        self.save_button=tk.Button(notice,text='Save & Apply',command=self.save,
                                   font=('TkDefaultFont',11,'bold'),padx=10,pady=8)
        self.save_button.grid(row=0,column=1,sticky='ns'); self.controls.append(self.save_button)
        tabs=ttk.Notebook(outer); tabs.grid(sticky='ew')
        peer_tab=ttk.Frame(tabs,padding=4); peer_tab.columnconfigure(0,weight=1)
        options_tab=ttk.Frame(tabs,padding=8); options_tab.columnconfigure(0,weight=1)
        tabs.add(peer_tab,text='Peers'); tabs.add(options_tab,text='Preferences')
        storage_tab=ttk.Frame(tabs,padding=8); storage_tab.columnconfigure(0,weight=1)
        tabs.add(storage_tab,text='Storage')
        table = ttk.LabelFrame(peer_tab,text='Outgoing peers',padding=10); table.grid(sticky='ew'); table.columnconfigure(0,weight=1)
        self.canvas=tk.Canvas(table,height=165,highlightthickness=0)
        bar=ttk.Scrollbar(table,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set); self.canvas.grid(row=0,column=0,sticky='ew'); bar.grid(row=0,column=1,sticky='ns')
        self.table=ttk.Frame(self.canvas); self.table.columnconfigure(2,weight=1)
        self.canvas_window=self.canvas.create_window((0,0),window=self.table,anchor='nw')
        self.table.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(self.canvas_window,width=e.width))
        add=ttk.Button(table,text='Add peer…',command=self.prompt_add); add.grid(row=1,column=0,sticky='w',pady=(8,0)); self.controls.append(add)
        self.add_panel=ttk.LabelFrame(table,text='New peer (Save & Apply after adding)',padding=6)
        self.add_panel.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(4,0))
        self.add_values=[tk.StringVar() for _ in range(3)]
        self.add_fields=[]
        for col,(label,var) in enumerate(zip(('Short hostname','SSH username','LAN IPv4 (optional)'),self.add_values)):
            ttk.Label(self.add_panel,text=label).grid(row=0,column=col,sticky='w',padx=3)
            field=ttk.Entry(self.add_panel,textvariable=var,width=18,exportselection=False)
            field.grid(row=1,column=col,sticky='ew',padx=3)
            field.bind('<Return>',lambda _event: self.submit_peer())
            field.bind('<Escape>',lambda _event: self.cancel_add())
            self.add_fields.append(field); self.controls.append(field)
            self.add_panel.columnconfigure(col,weight=1)
        self.add_feedback=tk.StringVar()
        for col,(label,callback) in enumerate((('Add',self.submit_peer),('Cancel',self.cancel_add)),3):
            button=ttk.Button(self.add_panel,text=label,command=callback)
            button.grid(row=1,column=col,padx=3); self.controls.append(button)
        ttk.Label(self.add_panel,textvariable=self.add_feedback,wraplength=710).grid(row=2,column=0,columnspan=5,sticky='w')
        self.add_panel.grid_remove()
        self.build_rows(config['peers'])
        self.policy_vars = {}
        prefs = ttk.LabelFrame(options_tab,text='Synchronization preferences (send and receive)',padding=8)
        prefs.grid(sticky='ew',pady=(8,0))
        for col,(key,label) in enumerate((('text','Text'),('images','Images'),('files','Files'))):
            v=tk.BooleanVar(value=config['policy'][key]); self.policy_vars[key]=v
            w=ttk.Checkbutton(prefs,text=label,variable=v); w.grid(row=0,column=col,sticky='w',padx=(0,18)); self.controls.append(w)
        for col,(key,label,lo,hi) in enumerate((('file_mib','File bundle limit (MiB)',1,16),('storage_mib','Received storage (MiB)',16,4096))):
            v=tk.StringVar(value=str(config['policy'][key])); self.policy_vars[key]=v
            box=ttk.Frame(prefs); box.grid(row=1,column=col,sticky='w',padx=(0,18))
            ttk.Label(box,text=label).pack(side='left')
            w=ttk.Spinbox(box,from_=lo,to=hi,textvariable=v,width=6,exportselection=False); w.pack(side='left'); self.controls.append(w)
        self.policy_vars['retention_days']=tk.StringVar(value=str(config['policy']['retention_days']))
        self.storage_info=tk.StringVar(value='Click Refresh usage to inspect received-file storage.')
        ttk.Label(storage_tab,textvariable=self.storage_info,wraplength=700).grid(sticky='w',pady=(5,8))
        row=ttk.Frame(storage_tab); row.grid(sticky='w')
        ttk.Label(row,text='Keep files for at least (days):').pack(side='left')
        w=ttk.Spinbox(row,from_=1,to=3650,textvariable=self.policy_vars['retention_days'],width=7,exportselection=False); w.pack(side='left',padx=8); self.controls.append(w)
        row=ttk.Frame(storage_tab); row.grid(sticky='w',pady=8)
        for label,cmd in [('Refresh usage',self.storage_usage),('Preview cleanup…',self.storage_preview)]:
            w=ttk.Button(row,text=label,command=cmd); w.pack(side='left',padx=(0,8)); self.controls.append(w)
            if label.startswith('Preview'): self.cleanup_button=w
        ttk.Label(storage_tab,text='Manual cleanup only. Pause sync before previewing. Files referenced by CopyQ history or current clipboard are protected. Do not copy, paste or edit history during cleanup.',wraplength=700).grid(sticky='w',pady=(0,6))
        ttk.Label(storage_tab,text='Cleanup affects received copies only, not original files or CopyQ history. Save settings to retain the age preference.',wraplength=700).grid(sticky='w')
        self.selection=tk.BooleanVar(value=config['selection'])
        w=ttk.Checkbutton(options_tab,text='Forward highlighted primary selections as text',variable=self.selection); w.grid(sticky='w',pady=(5,2)); self.controls.append(w)
        self.autostart=tk.BooleanVar(value=service.autostart_enabled())
        w=ttk.Checkbutton(options_tab,text='Start synchronization automatically at graphical login',variable=self.autostart); w.grid(sticky='w'); self.controls.append(w)
        ttk.Label(options_tab,text='Peer switches and removal affect outgoing sends only; SSH authorization is unchanged.',wraplength=710).grid(sticky='w',pady=(0,4))
        ttk.Label(options_tab,text='Passwords are never stored. Type SSH passwords in the terminal, not the clipboard.',wraplength=710).grid(sticky='w')
        actions=ttk.Frame(outer); actions.grid(sticky='ew',pady=6)
        for label,cmd in [('Test SSH connections',self.test),('Local SSH fingerprint',self.fingerprint),('Start / Resume',self.start),('Pause / Stop',self.stop)]:
            w=ttk.Button(actions,text=label,command=cmd); w.pack(side='left',padx=(0,6)); self.controls.append(w)
            if label=='Pause / Stop': self.stop_button=w
            if label=='Start / Resume': self.start_button=w
        ready, explanation=settings.identity_status()
        self.status=tk.StringVar(value='SSH tests check authentication only, not clipboard delivery.' if ready else explanation)
        ttk.Label(outer,textvariable=self.status,wraplength=710).grid(sticky='w')
        self.service_status=tk.StringVar(value='Checking background service…')
        ttk.Label(outer,textvariable=self.service_status).grid(sticky='w',pady=(5,0))
        ttk.Label(outer,text='Closing settings leaves synchronization running. Save applies changes to the background service.',wraplength=710).grid(sticky='w')
        self.close_panel=ttk.LabelFrame(outer,text='Unsaved changes',padding=6)
        self.close_panel.grid(sticky='ew',pady=(4,0))
        ttk.Label(self.close_panel,text='Save & Apply before closing?\nDiscard does not undo files written during a failed apply.',wraplength=430).pack(side='left',padx=4)
        self.close_buttons={}
        for label,choice in (('Save','save'),('Discard','discard'),('Cancel','cancel')):
            button=ttk.Button(self.close_panel,text=label,command=lambda c=choice: self.finish_close(c))
            button.pack(side='left',padx=4); self.close_buttons[choice]=button
        self.close_panel.grid_remove()
        self.saved_form = self.form_state()
        for v in (*self.policy_vars.values(), self.selection, self.autostart, *self.add_values):
            v.trace_add('write', self.edited)
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.current_state=service.state()
        self.confirmed=self.current_state=='active' and service.applied(self.applied_config)
        self.refresh()
        root.after(800,self.tick)

    def row_values(self):
        return {h:{'user':u.get().strip(),'address':a.get().strip(),'enabled':e.get()} for h,(u,a,e) in self.entries.items()}

    def build_rows(self, peers):
        for w in self.table.winfo_children(): w.destroy()
        self.entries={}; self.statuses={}; self.row_controls=[]; self.status_labels={}
        for col,label in enumerate(('Computer','SSH username','LAN IPv4 (blank = lookup)','Send','Connection')):
            ttk.Label(self.table,text=label).grid(row=0,column=col,sticky='w',padx=4,pady=(0,6))
        for row,(host,p) in enumerate(peers.items(),1):
            u=tk.StringVar(value=p['user']); a=tk.StringVar(value=p['address']); e=tk.BooleanVar(value=p['enabled'])
            self.entries[host]=(u,a,e)
            ttk.Label(self.table,text=host).grid(row=row,column=0,sticky='w',padx=4,pady=5)
            for col,v,width in ((1,u,12),(2,a,18)):
                w=ttk.Entry(self.table,textvariable=v,width=width,exportselection=False); w.grid(row=row,column=col,sticky='ew',padx=4); self.row_controls.append(w)
            w=ttk.Checkbutton(self.table,variable=e); w.grid(row=row,column=3,padx=4); self.row_controls.append(w)
            status=tk.StringVar(value='Not tested'); self.statuses[host]=status
            label=tk.Label(self.table,textvariable=status,width=19,anchor='w',justify='left',font=('TkDefaultFont',9))
            label.grid(row=row,column=4,sticky='ew',padx=4)
            self.status_labels[host]=label
            for v in (u,a,e): v.trace_add('write',lambda *args,h=host:self.edited(*args,host=h))
            w=ttk.Button(self.table,text='SSH key…',command=lambda h=host:self.key(h)); w.grid(row=row,column=5,padx=4); self.row_controls.append(w)
            w=ttk.Button(self.table,text='Remove',command=lambda h=host:self.prompt_remove(h)); w.grid(row=row,column=6,padx=4); self.row_controls.append(w)

    def add_peer(self, host, user, address=''):
        host=settings.hostname(host)
        peers=self.row_values()
        if host==self.local or host in peers: raise ValueError('Peer is already listed or is this computer')
        peers[host]={'user':user,'address':address,'enabled':True}
        settings.validate({'version':1,'host':self.local,'selection':self.selection.get(),'peers':peers},self.local)
        self.build_rows(peers); self.edited(); self.canvas.yview_moveto(1)

    def prompt_add(self):
        if self.busy or self.closing: return
        self.add_panel.grid()
        self.add_fields[0].focus_set()
        self.add_feedback.set('Enter the hostname and non-root SSH username. Address may be blank.')

    def cancel_add(self):
        if self.busy or self.closing: return
        for value in self.add_values: value.set('')
        self.add_feedback.set('')
        self.add_panel.grid_remove()

    def submit_peer(self):
        if self.busy or self.closing: return
        try:
            self.add_peer(*(value.get().strip() for value in self.add_values))
        except ValueError as exc:
            self.add_feedback.set(str(exc)); return
        self.cancel_add()
        self.status.set('Peer added. Click Save & Apply before synchronization.')

    def remove_peer(self,host):
        peers=self.row_values(); peers.pop(host); self.ssh_results.pop(host,None); self.build_rows(peers); self.edited()

    def prompt_remove(self,host):
        if messagebox.askyesno('Remove peer','Stop sending to '+host+'? This does not revoke its SSH keys or block inbound delivery.',parent=self.root):
            self.remove_peer(host)

    def form_state(self):
        # Compare the actual editable values, not a validated snapshot: invalid
        # or unfinished input must still count as an unsaved change.
        return ({h: (u.get(), a.get(), e.get()) for h, (u, a, e) in self.entries.items()},
                {k: v.get() for k, v in self.policy_vars.items()},
                self.selection.get(), self.autostart.get(),
                tuple(v.get() for v in self.add_values))

    def snapshot(self):
        policy={k:v.get() for k,v in self.policy_vars.items()}
        for k in ('file_mib','storage_mib','retention_days'):
            try: policy[k]=int(policy[k])
            except ValueError: raise ValueError('Enter whole-number limits and retention days') from None
        return settings.validate({'version':1,'host':self.local,'selection':self.selection.get(), 'peers':self.row_values(),'policy':policy},self.local)

    def dirty(self):
        return self.apply_failed or self.form_state()!=self.saved_form

    def needs_apply(self):
        return self.dirty() or (self.current_state=='active' and not self.confirmed)

    def edited(self, *_args, host=None):
        if host is not None:
            self.ssh_results.pop(host,None)
        if hasattr(self,'saved_form'):
            self.status.set('Unapplied changes. Click Save & Apply before using new settings.' if self.dirty()
                            else 'Edits match the saved settings.')
            self.refresh()

    def render_save_state(self):
        needs_apply=self.needs_apply()
        if self.applying:
            text='APPLYING SETTINGS…\nWaiting for background service confirmation.'; color='#ffe0a3'
        elif self.apply_failed:
            text='APPLY FAILED — CLICK SAVE & APPLY TO RETRY.\nChanges may be saved on disk; running settings are unconfirmed.'; color='#ffc4c4'
        elif needs_apply:
            text='UNAPPLIED CHANGES — CLICK SAVE & APPLY.\nSSH tests do not activate connections.'; color='#ffe0a3'
        elif self.current_state=='active':
            text='All changes saved and applied. SSH tests do not prove clipboard delivery.'; color='#d2f0d1'
        elif self.current_state in ('activating','reloading','deactivating'):
            text='Settings saved — waiting for the service.\nClipboard delivery is not confirmed.'; color='#ffe0a3'
        elif self.current_state in ('failed','unavailable'):
            text='Settings saved — synchronization is unavailable.\nCheck the background service before sending.'; color='#ffc4c4'
        else:
            text='No unapplied edits — synchronization paused.\nStart / Resume to activate saved settings.'; color='#e3e7eb'
        self.save_notice.configure(text=text,bg=color,fg='#202020')
        suffix=' — Applying settings' if self.applying else ' — SAVE & APPLY REQUIRED' if needs_apply else ''
        self.root.title('CopyQ LAN Sync — '+self.local+suffix)
        self.save_button.configure(state='normal' if needs_apply and not self.busy and not self.applying and not self.closing else 'disabled',
                                   bg='#ffbf47' if needs_apply else '#e3e7eb',fg='#202020',activebackground='#ffd27d',disabledforeground='#5e5e5e')
        form=self.form_state(); rows=form[0]
        global_changes=form[1:3]!=self.saved_form[1:3]
        for host,v in self.statuses.items():
            changed=self.apply_failed or global_changes or rows[host]!=self.saved_form[0].get(host)
            ssh=self.ssh_results.get(host,'Not tested')
            if changed or (self.current_state=='active' and not self.confirmed):
                label=(ssh if ssh!='Not tested' else 'Not applied')+'\nSAVE REQUIRED'; bg='#ffe0a3'
            elif not rows[host][2]:
                label=ssh+'\nOutgoing disabled'; bg='#e3e7eb'
            elif self.current_state!='active':
                label=ssh+'\nNot running'; bg='#ffc4c4' if ssh in ('SSH check failed','No SSH identity','Unresolved','Setup failed','Host key untrusted','Auth denied','Wrong hostname','SSH timed out','SSH not verified') else '#e3e7eb'
            else:
                label=ssh+'\nConfig applied'; bg='#d2f0d1' if ssh=='SSH verified' else '#ffc4c4' if ssh in ('SSH check failed','No SSH identity','Unresolved','Setup failed','Host key untrusted','Auth denied','Wrong hostname','SSH timed out','SSH not verified') else '#e3e7eb'
            v.set(label); self.status_labels[host].configure(bg=bg,fg='#202020')

    def wait_for_apply(self, config):
        # The existing synchronous save/close contract is kept, but the long
        # systemd job runs off the Tk thread. Disable edits and closing until it
        # completes; Tk continues processing repaint and window events.
        done=tk.BooleanVar(master=self.root,value=False)
        result=queue.Queue(maxsize=1)
        deadline=time.monotonic()+215
        def worker():
            try:
                service.apply_running(config)
                result.put(None)
            except Exception as exc:
                result.put(exc)
        def poll():
            if result.empty() and time.monotonic()<deadline: self.root.after(50,poll)
            else: done.set(True)
        threading.Thread(target=worker,daemon=True).start()
        self.root.after(50,poll); self.root.wait_variable(done)
        try:
            error=result.get_nowait()
        except queue.Empty:
            raise RuntimeError('Timed out waiting for configuration application') from None
        if error is not None:
            raise RuntimeError('Running service did not confirm the saved configuration') from error

    def save(self, restart=True):
        if self.busy: return False
        if any(v.get() for v in self.add_values):
            self.status.set('Finish adding the peer or cancel the new peer form before saving.'); return False
        self.applying=True; self.busy=True; self.refresh(); self.root.update_idletasks()
        try:
            config=self.snapshot()
            before=service.state()
            if before in ('unavailable','deactivating'):
                raise RuntimeError('Wait for the service manager to become available')
            settings.save(config,self.local)
            service.set_autostart(self.autostart.get())
            running=restart and before in ('active','activating','reloading')
            if running:
                self.wait_for_apply(config)
            self.current_state=service.state()
            confirmed=self.current_state=='active' and service.applied(config)
            if running and not confirmed:
                raise RuntimeError('Configuration application could not be confirmed')
            self.applied_config=config; self.confirmed=confirmed
            self.saved_form=self.form_state(); self.apply_failed=False
            audit('PASS: saved local settings'+(' and verified running configuration' if running else ''))
            self.status.set('Settings saved and applied.' if running else 'Settings saved. Start / Resume to activate synchronization.')
            return True
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
            self.apply_failed=True; self.confirmed=False
            self.status.set('Could not apply all settings: '+str(exc)+'. Retry Save & Apply; running configuration is unconfirmed.')
            audit('WARN: settings application failed ('+type(exc).__name__+')')
            return False
        finally:
            self.applying=False; self.busy=False; self.refresh()

    def refresh(self):
        for w in self.controls+self.row_controls:
            w.configure(state='disabled' if self.busy or self.closing else 'normal')
        if self.closing: return
        active=self.current_state in ('active','activating','reloading')
        unavailable=self.current_state in ('unavailable','deactivating')
        self.start_button.configure(state='disabled' if active or unavailable or self.busy or self.closing or self.dirty() else 'normal')
        self.stop_button.configure(state='normal' if active and not self.busy and not self.closing else 'disabled')
        self.cleanup_button.configure(state='normal' if self.current_state in ('inactive','failed') and not self.busy and not self.closing else 'disabled')
        detail=''
        if self.current_state=='active' and self.confirmed:
            detail=' (previous settings confirmed)' if self.dirty() else ' (saved configuration confirmed)'
        self.service_status.set('Background service: '+self.current_state+detail)
        self.render_save_state()

    def test(self):
        try: config=self.snapshot()
        except ValueError as exc: messagebox.showerror('Settings',str(exc),parent=self.root); return
        self.ssh_results={h:'Testing SSH…' for h in config['peers']}
        self.busy=True; self.refresh(); self.status.set('Testing SSH authentication only…')
        def worker():
            try:
                peer.activate_settings(config,self.local)
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=4) as pool:
                    jobs={h:pool.submit(peer.check_mesh_peer,p['user'],h) for h,p in config['peers'].items()}
                    for h,f in jobs.items():
                        result=f.result(); audit(result)
                        self.results.put((h,connection_label(result)))
            except Exception:
                self.results.put(('!','SSH test failed. Review peer address and authentication; unapplied changes still require Save & Apply.'))
            else:
                self.results.put(('!','SSH test finished. Click Save & Apply if changes are unapplied. SSH success does not prove clipboard delivery.'))
        threading.Thread(target=worker,daemon=True).start()

    @staticmethod
    def storage_text(counts):
        bundles, files, used=counts
        return f'{files} received files in {bundles} bundles; {used/1048576:.2f} MiB stored.'

    def storage_work(self, kind, fn):
        if self.busy: return
        self.storage_deleting=(kind=='done')
        self.busy=True; self.refresh(); self.storage_info.set('Checking received-file storage…')
        def worker():
            try: self.results.put(('storage-'+kind,fn()))
            except Exception as exc:
                # Never put filenames, paths or clipboard contents in the UI/log.
                audit('WARN: storage operation failed ('+type(exc).__name__+')')
                self.results.put(('storage-error',kind))
        threading.Thread(target=worker,daemon=True).start()

    def storage_usage(self):
        self.storage_work('usage',lambda:storage.summary(storage.inventory()))

    def storage_preview(self):
        try: days=self.snapshot()['policy']['retention_days']
        except ValueError as exc: messagebox.showerror('Storage',str(exc),parent=self.root); return
        self.storage_work('preview',lambda:(days,storage.preview(days)))

    def storage_result(self, kind, result):
        self.storage_deleting=False
        self.busy=False; self.refresh()
        if kind=='storage-error':
            self.storage_info.set('Storage check or cleanup failed. No further deletion attempted. Pause sync, keep CopyQ running, and refresh usage.')
        elif kind=='storage-usage': self.storage_info.set(self.storage_text(result))
        elif kind=='storage-done':
            self.storage_info.set('Removed: '+self.storage_text(result)); audit('PASS: manual received-storage cleanup; bundles='+str(result[0])+' files='+str(result[1])+' bytes='+str(result[2]))
        elif kind=='storage-preview':
            days,(counts,approved,protected)=result
            self.storage_info.set(self.storage_text(counts)+f' {protected} bundles protected by CopyQ.')
            if not approved:
                messagebox.showinfo('Storage','No eligible unreferenced bundles to remove.',parent=self.root); return
            detail=self.storage_text(storage.summary(approved))
            if messagebox.askyesno('Confirm permanent cleanup',detail+'\n\nPermanently delete these unreferenced received copies? CopyQ references will be checked again. Do not copy, paste, or edit history until finished. Files used outside CopyQ may still be referenced by other applications.',parent=self.root):
                self.storage_work('done',lambda:storage.cleanup(approved,days))

    def fingerprint(self):
        try:
            p=subprocess.run(['ssh-keygen','-lf','/etc/ssh/ssh_host_ed25519_key.pub'],capture_output=True,text=True,timeout=5)
            value=p.stdout.strip() if p.returncode==0 else 'Local ED25519 host key unavailable.'
        except (OSError,subprocess.TimeoutExpired): value='Local ED25519 host key unavailable.'
        messagebox.showinfo('Local SSH host key',value,parent=self.root)

    def key(self,host):
        if self.busy or self.closing: return
        ready, explanation=settings.identity_status()
        if not ready:
            self.ssh_results[host]='No SSH identity'; self.refresh()
            self.status.set(explanation); audit('WARN: local SSH identity requires review'); return
        try:
            config=self.snapshot(); peer.activate_settings(config,self.local)
            user=config['peers'][host]['user']; ip=peer.resolve_peer(user,host)
            if not ip:
                self.ssh_results[host]='Unresolved'; self.refresh()
                self.status.set(host+': address not resolved; computer may be offline. Blank IP remains valid.'); return
            cmd=terminal_args([PYTHON,'-I','-B',str(HERE/'gui.py'),'--authorize',host,user,ip])
            # Clicking SSH key explicitly requests the terminal. The terminal
            # itself checks host identity and prompts for verification/password.
            self.auth_proc=subprocess.Popen(cmd,start_new_session=True)
            self.auth_peer=(user,host)
            self.busy=True; self.refresh()
            self.ssh_results[host]='Authorizing…'; self.refresh()
            self.status.set('Finish SSH key setup in the terminal. Verify host fingerprint; type passwords there. Save & Apply any changes.')
        except (OSError,ValueError) as exc:
            self.ssh_results[host]='Setup failed'; self.refresh()
            self.status.set('SSH key setup failed: '+str(exc))

    def verify_authorization(self,user,host):
        # Do not trust the terminal emulator exit code: it may merely have
        # launched a separate terminal, or the user may have cancelled.
        self.ssh_results[host]='Testing…'; self.refresh()
        self.status.set('SSH terminal closed; verifying '+host+'…')
        def worker():
            try:
                result=peer.check_mesh_peer(user,host)
                audit(result)
                label=connection_label(result)
            except Exception:
                label='SSH check failed'
            self.results.put((host,label))
            self.results.put(('!',host+': '+label+('.' if label=='SSH verified' else '. Finish the terminal if still open, then Test SSH connections again.')+' Unapplied changes require Save & Apply.'))
        threading.Thread(target=worker,daemon=True).start()

    def start(self):
        if self.busy or self.dirty():
            self.status.set('Click Save & Apply before starting synchronization.'); return
        if not self.save(restart=False): return
        try:
            service.action('start'); audit('RUN: user service start'); self.status.set('Starting background synchronization…')
            self.current_state='activating'; self.refresh()
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc: messagebox.showerror('Start',str(exc),parent=self.root)

    def stop(self):
        try:
            service.action('stop'); audit('RUN: user service stop'); self.status.set('Pausing synchronization. CopyQ stays running.')
            self.current_state='deactivating'; self.refresh()
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc: messagebox.showerror('Stop',str(exc),parent=self.root)

    def close(self):
        if self.applying:
            self.status.set('Finish applying settings before closing.'); return
        if self.closing or self.root.grab_current() is not None:
            return
        if getattr(self,'storage_deleting',False):
            self.status.set('Finish storage cleanup before closing settings.'); return
        if not self.needs_apply():
            self.root.destroy(); return
        if self.busy:
            self.status.set('Finish the current operation before closing with unsaved changes.'); return
        self.closing = True
        self.close_panel.grid()
        self.refresh()
        self.close_buttons['cancel'].focus_set()

    def finish_close(self, choice):
        if not self.closing or choice not in ('save','discard','cancel'): return
        if choice == 'discard':
            self.root.destroy(); return
        self.closing = False
        self.close_panel.grid_remove()
        self.refresh()
        if choice == 'save' and self.save():
            self.root.destroy()

    def tick(self):
        if self.auth_proc is not None and self.auth_proc.poll() is not None:
            self.auth_proc=None
            user,host=self.auth_peer; self.auth_peer=None
            self.verify_authorization(user,host)
        while True:
            try: h,msg=self.results.get_nowait()
            except queue.Empty: break
            if h=='!':
                self.busy=False; self.status.set(msg)
                for host,value in list(self.ssh_results.items()):
                    if value=='Testing SSH…': self.ssh_results[host]='SSH not verified'
            elif h.startswith('storage-'): self.storage_result(h,msg)
            elif h in self.statuses: self.ssh_results[h]=msg
        self.current_state=service.state()
        self.confirmed=self.current_state=='active' and service.applied(self.applied_config)
        self.refresh()
        self.root.after(1000,self.tick)


# Linux abstract UNIX sockets provide atomic single ownership and disappear
# when the last descriptor closes, including after abnormal process exit.
# No configuration or clipboard data is exchanged; both ends check the UID.
def same_user(sock):
    _, uid, _ = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
    return uid == os.getuid()


def settings_instance(address=None):
    address = address if address is not None else '\0copyq-lan-sync-settings-v1-' + str(os.getuid())
    deadline = time.monotonic() + 2
    while True:
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.bind(address)
        except OSError as exc:
            listener.close()
            if exc.errno != errno.EADDRINUSE:
                raise
        else:
            try:
                listener.listen(32)
                listener.setblocking(False)
                return listener
            except BaseException:
                listener.close()
                raise
        # Another instance owns the address. It may still be starting or
        # closing; retry the atomic bind if its listener is not ready.
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(0.2)
            try:
                client.connect(address)
            except OSError as exc:
                if exc.errno not in (errno.ECONNREFUSED, errno.EAGAIN, errno.ETIMEDOUT) and not isinstance(exc, TimeoutError):
                    raise
                if time.monotonic() >= deadline:
                    raise RuntimeError('Settings activation timed out') from None
                time.sleep(0.05)
                continue
            if not same_user(client):
                raise ValueError('Settings activation endpoint belongs to another user')
            return None


def raise_settings(root):
    # Tk's window-manager requests are best effort on Wayland. Never force
    # compositor focus or interfere with an active modal dialog.
    root.deiconify()
    grabbed = root.grab_current()
    target = grabbed.winfo_toplevel() if grabbed is not None else root
    target.lift()
    target.focus_set()


def poll_settings(listener, root):
    requested = False
    for _ in range(32):
        try:
            client, _ = listener.accept()
        except BlockingIOError:
            break
        with client:
            try:
                requested = same_user(client) or requested
            except OSError:
                continue
    if requested:
        try:
            raise_settings(root)
        except tk.TclError:
            pass  # A closing window or compositor may reject a focus request.
    root.after(100, poll_settings, listener, root)


def main():
    os.umask(0o077)
    if len(sys.argv)==5 and sys.argv[1]=='--authorize':
        authorize(*sys.argv[2:]); return
    if len(sys.argv)!=1: raise SystemExit(2)
    try:
        listener = settings_instance()
    except (OSError, ValueError, RuntimeError):
        audit('WARN: settings instance activation unavailable')
        print('Settings activation unavailable; close the existing window and retry.', file=sys.stderr)
        return 1
    if listener is None:
        return 0
    with listener:
        root=tk.Tk()
        try:
            local,_=peer.local_mesh()
            Window(root,local,settings.load(local))
            # OS signals terminate this GUI even inside a Tk modal event loop.
            # The normal window close path still protects unsaved edits.
            for sig in (signal.SIGINT,signal.SIGTERM):
                signal.signal(sig,signal.SIG_DFL)
        except (OSError,ValueError) as exc:
            messagebox.showerror('CopyQ LAN Sync',str(exc),parent=root); root.destroy(); return
        root.after(0, poll_settings, listener, root)
        root.mainloop()

if __name__=='__main__': sys.exit(main())
