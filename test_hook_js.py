import json
import subprocess
import peer
script='const off='+json.dumps(peer.hook_script(selection=False).split('\n',1)[1])+';\nconst on='+json.dumps(peer.hook_script(selection=True).split('\n',1)[1])+';\n'+r'''
const vm=require('vm'), assert=require('assert');
function run(formats,enabled=false){let calls=[];const ctx={dataFormats:()=>Object.keys(formats),data:m=>formats[m]||'',str:x=>String(x),execute:(...a)=>calls.push(a)};vm.runInNewContext(enabled?on:off,ctx);return calls;}
function check(data,mime,enabled=false){const a=run(data,enabled);assert.equal(a.length,1);assert.equal(a[0][5],mime);assert.equal(a[0][6],null);}
check({'text/plain':'hello'},'text/plain');check({'text/plain':'fallback','image/png':'PNG'},'image/png');check({'image/jpeg':'JPEG'},'image/jpeg');
let selected={'application/x-copyq-clipboard-mode':'selection','text/plain':'hello'}; assert.equal(run(selected).length,0);check(selected,'text/plain',true);
for(const mark of [{'application/x-copyq-owner':'1'},{'application/x-copyq-secret':'1'},{'application/x-copyq-hidden':'1'},{'x-kde-passwordManagerHint':'secret'}])assert.equal(run({...selected,...mark},true).length,0);
check({'text/uri-list':'file:///tmp/test','text/plain':'fallback'},'text/uri-list');check({'x-special/gnome-copied-files':'copy\nfile:///tmp/test'},'gnome-files');
assert.equal(run({'text/uri-list':'file:///tmp/test','application/x-kde-cutselection':'1'})[0][4],'diagnostic');assert.equal(run({'x-special/gnome-copied-files':'cut\nfile:///tmp/test','text/uri-list':'file:///tmp/test'})[0][4],'diagnostic');assert.equal(run({'text/html':'only html'}).length,0);
check({'application/x-kde4-urilist':'file:///tmp/test'},'text/uri-list');
check({'text/uri-list':'','x-special/gnome-copied-files':'copy\nfile:///tmp/test'},'gnome-files');
assert.equal(run({'text/uri-list':''})[0][5],'file-empty');
check({'text/uri-list':'file:///tmp/test\r\n\0'},'text/uri-list');
check({'x-special/gnome-copied-files':'copy\nfile:///tmp/test\0'},'gnome-files');
assert.equal(run({'text/uri-list':'file:///tmp/test\0','application/x-kde-cutselection':'1\0'})[0][5],'file-cut');
check({'text/uri-list':'unusable conversion','x-special/gnome-copied-files':'copy\nfile:///tmp/test\0'},'gnome-files');
check({'x-special/gnome-copied-files':'','text/uri-list':'file:///tmp/test'},'text/uri-list');
console.log('PASS: 22 mocked JavaScript event cases');
'''
subprocess.run(['node','-'],input=script.encode(),check=True)
import settings
for key, payloads in [('text',[{'text/plain':'sample'},{'application/x-copyq-clipboard-mode':'selection','text/plain':'sample'}]),('images',[{'image/png':'PNG','text/plain':'fallback'},{'image/jpeg':'JPEG'}]),('files',[{'text/uri-list':'file:///tmp/sample','text/plain':'fallback'},{'x-special/gnome-copied-files':'copy\nfile:///tmp/sample'}])]:
    hook=peer.hook_script(selection=True,policy=dict(settings.POLICY,**{key:False})).split('\n',1)[1]
    check='const vm=require("vm"),assert=require("assert"); const script='+json.dumps(hook)+'; for(const f of '+json.dumps(payloads)+'){let calls=[];vm.runInNewContext(script,{dataFormats:()=>Object.keys(f),data:m=>f[m]||"",str:String,execute:(...a)=>calls.push(a)}); assert.equal(calls.length,0);}'
    subprocess.run(['node','-'],input=check.encode(),check=True)
print('PASS: 6 disabled-content JavaScript cases')
