/* Engine launcher: the initial new/saved project paths in the real interface logic. */
const assert=require('node:assert/strict');

module.exports=async({context,ids})=>{
 assert.equal(ids.launcher.hidden,false,'The engine menu is the initial screen');
 assert.equal(ids['entry-form-panel'].hidden,true,'No project form before a path is chosen');
 assert.equal(ids['character-builder'].hidden,true,'Character creation follows the chosen path');
 assert.equal(ids['resume'].hidden,true,'A fresh browser has no recorded seat');
 assert.match(ids['launcher-session'].textContent,/NO RECORDED SEAT/);
 assert.equal(ids['new-project'].tagName,'BUTTON');
 assert.equal(ids['saved-project'].tagName,'BUTTON');

 // NEW PROJECT opens field creation with seed, templates and character creation.
 await ids['new-project'].click();
 assert.equal(ids.launcher.hidden,true);
 assert.equal(ids['entry-form-panel'].hidden,false);
 assert.equal(ids['character-builder'].hidden,false);
 assert.equal(ids['join-code'].hidden,true,'A new project creates its room instead of joining one');
 assert.equal(ids['join-seed'].hidden,false);
 assert.equal(ids['join-templates'].hidden,false);
 assert.equal(ids['saved-drafts'].hidden,true);
 assert.equal(ids['entry-submit'].textContent,'CREATE PROJECT →');
 assert.match(ids['entry-mode'].textContent,/NEW PROJECT/);

 await ids['entry-back'].click();
 assert.equal(ids.launcher.hidden,false);
 assert.equal(ids['entry-form-panel'].hidden,true);
 assert.equal(ids['character-builder'].hidden,true);

 // SAVED PROJECT rejoins a recorded room and exposes stored drafts.
 await ids['saved-project'].click();
 assert.equal(ids['join-code'].hidden,false);
 assert.equal(ids['join-seed'].hidden,true,'A saved project does not need a new seed');
 assert.equal(ids['join-templates'].hidden,true);
 assert.equal(ids['saved-drafts'].hidden,false);
 assert.equal(ids['entry-submit'].textContent,'JOIN SAVED FIELD →');
 assert.match(ids['entry-mode'].textContent,/SAVED PROJECT/);

 ids.name.value='Saved explorer';
 await ids['join-form'].requestSubmit();
 assert.match(ids.error.textContent,/room code/);
 assert.equal(context.sessionStorage.getItem('rose-session'),null,'A rejoin without a code creates nothing');

 await ids['saved-character-draft'].click();
 assert.match(ids['character-message'].textContent,/No saved character draft/);

 // Leave the flow on a new project for the rest of the interface run.
 await ids['entry-back'].click();
 await ids['new-project'].click();
 assert.equal(ids['entry-form-panel'].hidden,false);
 console.log('PASS: engine launcher — initial new/saved paths, mode-specific fields and claim, required room code for a saved rejoin, and stored-draft access.');
};
