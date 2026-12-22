import json, subprocess, storage
names=['received-abcdefgh','received-ijklmnop','received-qrstuvwx','received-12345678']
js='const script='+json.dumps(storage.reference_script(names))+';\n'+r'''
const vm=require('vm'),assert=require('assert');
function scan(tabs,clip,sel){let t='first',out;function live(o,m){if(o===undefined)return undefined;return m==='?'?Object.keys(o).join('\n'):o[m];}
vm.runInNewContext(script,{tab:(n)=>n===undefined?Object.keys(tabs):(t=n),size:()=>tabs[t].length,getItem:i=>tabs[t][i],clipboard:m=>live(clip,m),selection:m=>live(sel,m),str:String,print:s=>out=JSON.parse(s),fail:()=>{throw Error('scan failed')}});return out;}
let r=scan({first:[{'text/plain':'no match'}],other:[{'text/uri-list':'file:///private/received-abcdefgh/sensitive%20file'}]}, {'x-special/gnome-copied-files':'copy\nfile:///private/received-ijklmnop/file'}, {'text/plain':'/private/received-qrstuvwx/file'});
assert.equal(r.complete,true);assert.deepEqual(r.protected.sort(),['received-abcdefgh','received-ijklmnop','received-qrstuvwx']);assert(!JSON.stringify(r).includes('sensitive'));
assert.deepEqual(scan({first:[{'text/plain':'some text'}]}, {}, undefined).protected,[]);
assert.throws(()=>scan({first:[{}]}, {},undefined));
console.log('PASS: 3 mocked storage reference scan cases');
'''
subprocess.run(['node','-'],input=js.encode(),check=True)
