/* Launcher save protection: dated copy download, file checks and restore in the real interface logic. */
const assert=require('node:assert/strict');

module.exports=async({ids,base})=>{
 const waitFor=async(predicate,describe)=>{const deadline=Date.now()+10000;while(!predicate()&&Date.now()<deadline)await new Promise(r=>setTimeout(r,10));assert.ok(predicate(),describe());};

 // The save protection panel sits on the launcher, hidden while the creation form is open.
 assert.equal(ids.launcher.hidden,false,'The launcher panel is visible');
 assert.equal(ids['save-protection'].hidden,false,'Save protection is part of the launcher');
 assert.equal(ids['save-download'].tagName,'BUTTON');
 assert.equal(ids['save-restore'].tagName,'BUTTON');
 assert.equal(ids['save-restore'].hidden,true,'Restore waits for a chosen file');
 assert.equal(ids['save-message'].textContent,'');
 assert.equal(ids['save-restore-file'].tagName,'INPUT');

 const copyResponse=await fetch(base+'/save-copy');
 assert.equal(copyResponse.status,200,'The host serves a save copy');
 assert.match(copyResponse.headers.get('Content-Type')||'',/application\/vnd\.sqlite3/);
 assert.match(copyResponse.headers.get('Content-Disposition')||'',/attachment; filename="Rose-save-copy-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3"/);
 const copyBytes=new Uint8Array(await copyResponse.arrayBuffer());
 assert.equal(Buffer.from(copyBytes.slice(0,15)).toString('ascii'),'SQLite format 3');

 // Download uses the host copy endpoint and names the dated file.
 await ids['save-download'].click();
 await waitFor(()=>/^Downloaded Rose-save-copy-.*\.sqlite3\./.test(ids['save-message'].textContent),()=>'Download message: '+ids['save-message'].textContent);
 assert.equal(ids['save-download'].disabled,false,'The download control returns after the copy');

 // Empty and oversized files are refused before any upload.
 await ids['save-restore-file'].onchange({target:{files:[{name:'empty.sqlite3',size:0,text:async()=>''}],value:'empty.sqlite3'}});
 assert.match(ids['save-message'].textContent,/empty/);
 assert.equal(ids['save-restore'].hidden,true);
 await ids['save-restore-file'].onchange({target:{files:[{name:'huge.sqlite3',size:134217729,text:async()=>''}],value:'huge.sqlite3'}});
 assert.match(ids['save-message'].textContent,/128 MiB/);
 assert.equal(ids['save-restore'].hidden,true);

 // A damaged file is sent, refused by the host with a clear error, and keeps the control available.
 const badText='not a sqlite database';
 const bad=Object.assign(new Blob([badText],{type:'application/vnd.sqlite3'}),{name:'broken.sqlite3'});
 await ids['save-restore-file'].onchange({target:{files:[bad],value:'broken.sqlite3'}});
 assert.equal(ids['save-restore'].hidden,false);
 assert.match(ids['save-message'].textContent,/Selected “broken\.sqlite3”\. Press REPLACE ALL WORLDS/);
 await ids['save-restore'].click();
 await waitFor(()=>/not a SQLite database/.test(ids['save-message'].textContent),()=>'Damaged copy message: '+ids['save-message'].textContent);
 assert.match(ids['save-message'].textContent,/cannot be restored/);
 assert.equal(ids['save-restore'].hidden,false,'A refused restore keeps the chosen file for another try');
 assert.equal(ids['save-restore'].disabled,false);

 // A valid downloaded copy is restored and the message names the safety copy.
 const good=Object.assign(new Blob([copyBytes],{type:'application/vnd.sqlite3'}),{name:'Rose-save-copy-test.sqlite3'});
 await ids['save-restore-file'].onchange({target:{files:[good],value:'Rose-save-copy-test.sqlite3'}});
 assert.equal(ids['save-restore'].hidden,false);
 await ids['save-restore'].click();
 await waitFor(()=>/^Restored 0 saved worlds from Rose-save-copy-test\.sqlite3\. The previous database is kept as worlds-before-restore-.*\.sqlite3\./.test(ids['save-message'].textContent),()=>'Restore message: '+ids['save-message'].textContent);
 assert.equal(ids['save-restore'].hidden,true);
 assert.equal(ids['save-restore'].disabled,false);
 assert.equal(ids['save-restore-file'].value,'');
 console.log('PASS: launcher save protection — dated copy download, empty and oversized file checks, refused damaged copy with a clear error, and restore with the safety copy named.');
};
