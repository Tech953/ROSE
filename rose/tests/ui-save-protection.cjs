/* Launcher save protection: dated copy download, file checks and restore in the real interface logic. */
const assert=require('node:assert/strict');

module.exports=async({ids,base})=>{
 const waitFor=async(predicate,describe)=>{const deadline=Date.now()+10000;while(!predicate()&&Date.now()<deadline)await new Promise(r=>setTimeout(r,10));assert.ok(predicate(),describe());};

 // The save protection panel sits on the launcher, hidden while the creation form is open.
 assert.equal(ids.launcher.hidden,false,'The launcher panel is visible');
 assert.equal(ids['save-protection'].hidden,false,'Save protection is part of the launcher');
 assert.equal(ids['save-recovery'].hidden,true,'Recovery mode stays hidden for a good database');
 assert.equal(ids['launcher-grid'].hidden,false,'The project cards show for a good database');
 assert.equal(ids['save-recovery-reason'].textContent,'');
 assert.equal(ids['save-download'].tagName,'BUTTON');
 assert.equal(ids['save-download'].hidden,false);
 assert.equal(ids['save-backup-now'].tagName,'BUTTON');
 assert.equal(ids['save-backup-now'].hidden,false,'Back up now shows for a good database');
 assert.equal(ids['save-last-copy'].tagName,'P');
 assert.equal(ids['save-restore'].tagName,'BUTTON');
 assert.equal(ids['save-restore'].hidden,true,'Restore waits for a chosen file');
 assert.equal(ids['save-backup-select'].tagName,'SELECT');
 assert.equal(ids['save-backup-restore'].tagName,'BUTTON');
 assert.equal(ids['save-backup-restore'].hidden,true,'Dated backup restore waits for a choice');
 assert.equal(ids['save-message'].textContent,'');
 assert.equal(ids['save-restore-file'].tagName,'INPUT');

 // The host lists its dated startup copy, shows the last-copy time and makes a copy on Back up now.
 await waitFor(()=>ids['save-backup-select'].children.length>1&&!ids['save-backups'].hidden,()=>'Dated backups listed: '+ids['save-backup-select'].children.length);
 assert.match(ids['save-last-copy'].textContent,/^Last copy: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/);
 const backupsBefore=ids['save-backup-select'].children.length;
 await ids['save-backup-now'].click();
 await waitFor(()=>/^Saved worlds-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save with \d+ saved worlds? and \d+ lore entr(?:y|ies)\.$/.test(ids['save-message'].textContent)&&ids['save-backup-select'].children.length>backupsBefore,()=>'Back up now result: '+ids['save-message'].textContent+' / '+ids['save-backup-select'].children.length);
 assert.equal(ids['save-backup-now'].disabled,false,'Back up now returns after the copy');
 assert.match(ids['save-last-copy'].textContent,/^Last copy: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/);
 // The launcher restores the newest dated copy after a second click.
 const backupNames=ids['save-backup-select'].children.slice(1).map(option=>option.value);
 assert.ok(backupNames.some(name=>/^worlds-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$/.test(name)),'A dated backup name is offered: '+backupNames.join(', '));
 const backupName=backupNames[0],escaped=backupName.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 assert.match(ids['save-backup-select'].children[1].textContent,/saved worlds?/);
 ids['save-backup-select'].value=backupName;
 await ids['save-backup-select'].onchange({target:{value:backupName}});
 assert.equal(ids['save-backup-restore'].hidden,false);
 assert.equal(ids['save-restore'].hidden,true);
 assert.match(ids['save-message'].textContent,new RegExp('Selected dated backup “'+escaped+'”'));
 await ids['save-backup-restore'].click();
 await waitFor(()=>new RegExp('^Restored \\d+ saved worlds? from '+escaped+'\\. The previous database and lore pack are kept as worlds-before-restore-.*\\.rose-save\\.$').test(ids['save-message'].textContent),()=>'Dated backup restore message: '+ids['save-message'].textContent);
 assert.equal(ids['save-backup-restore'].hidden,true);
 assert.equal(ids['save-backup-restore'].disabled,false);
 assert.equal(ids['save-backup-select'].value,'');

 const copyResponse=await fetch(base+'/save-copy');
 assert.equal(copyResponse.status,200,'The host serves a save copy');
 assert.match(copyResponse.headers.get('Content-Type')||'',/application\/vnd\.rose\.save/);
 assert.match(copyResponse.headers.get('Content-Disposition')||'',/attachment; filename="Rose-save-copy-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save"/);
 const copyBytes=new Uint8Array(await copyResponse.arrayBuffer());
 assert.equal(Buffer.from(copyBytes.slice(0,4)).toString('hex'),'504b0304','The save copy is a ZIP archive');

 // Download uses the host copy endpoint and names the dated file.
 await ids['save-download'].click();
 await waitFor(()=>/^Downloaded Rose-save-copy-.*\.rose-save\. It includes the lore pack\./.test(ids['save-message'].textContent),()=>'Download message: '+ids['save-message'].textContent);
 assert.equal(ids['save-download'].disabled,false,'The download control returns after the copy');

 // Empty and oversized files are refused before any upload.
 await ids['save-restore-file'].onchange({target:{files:[{name:'empty.rose-save',size:0,text:async()=>''}],value:'empty.rose-save'}});
 assert.match(ids['save-message'].textContent,/empty/);
 assert.equal(ids['save-restore'].hidden,true);
 await ids['save-restore-file'].onchange({target:{files:[{name:'huge.rose-save',size:134217729,text:async()=>''}],value:'huge.rose-save'}});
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
 const good=Object.assign(new Blob([copyBytes],{type:'application/vnd.rose.save'}),{name:'Rose-save-copy-test.rose-save'});
 await ids['save-restore-file'].onchange({target:{files:[good],value:'Rose-save-copy-test.rose-save'}});
 assert.equal(ids['save-restore'].hidden,false);
 await ids['save-restore'].click();
 await waitFor(()=>/^Restored 0 saved worlds from Rose-save-copy-test\.rose-save\. The previous database and lore pack are kept as worlds-before-restore-.*\.rose-save\./.test(ids['save-message'].textContent),()=>'Restore message: '+ids['save-message'].textContent);
 assert.equal(ids['save-restore'].hidden,true);
 assert.equal(ids['save-restore'].disabled,false);
 assert.equal(ids['save-restore-file'].value,'');
 console.log('PASS: launcher save protection — dated startup backup restore, Back up now with last-copy time, dated copy download, empty and oversized file checks, refused damaged copy with a clear error, and restore with the safety copy named.');
};
