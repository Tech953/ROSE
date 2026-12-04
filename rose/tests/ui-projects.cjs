/* Project creation templates in the real interface logic. DOM behavior is modeled, not browser-certified. */
const assert=require('node:assert/strict');
const clone=value=>JSON.parse(JSON.stringify(value));
const waitFor=async(predicate,describe)=>{const deadline=Date.now()+10000;while(!predicate()&&Date.now()<deadline)await new Promise(r=>setTimeout(r,10));assert.ok(predicate(),describe());};

module.exports=async({context,ids,get,base})=>{
 const catalog=await fetch(base+'/catalog').then(r=>r.json());
 await waitFor(()=>context.RoseProjects.ready,()=>'Project templates became available: '+ids.error.textContent);
 const starters=catalog.engine.projects;
 assert.ok(starters.length>=4,'Host publishes starter projects');
 assert.deepEqual(ids['project-template'].children.map(o=>o.value),starters.map(s=>s.id),'The menu lists every starter project');
 assert.match(ids['project-note'].textContent,new RegExp(starters[0].description.slice(0,24)));

 // Applying a starter fills the seed, profile, variables and character record.
 const starter=starters.find(s=>s.id==='hazard-frontier')||starters[0];
 ids['project-template'].value=starter.id;ids['project-template'].onchange();
 await ids['project-apply'].click();
 const doc=starter.project;
 assert.equal(ids['project-name'].value,doc.name);
 assert.equal(ids.seed.value,doc.seed);
 assert.equal(ids['engine-profile'].value,doc.profile);
 assert.equal(get('rule-generation-hostility').value,doc.rules.generation.hostility);
 assert.equal(get('rule-combat-trigger_distance').value,doc.rules.combat.trigger_distance);
 assert.match(ids['project-message'].textContent,/Applied/);

 // The exported document is a validated Rose-project v1 record built from the visible fields.
 const bundle=context.RoseProjects.bundle();
 assert.equal(bundle.format,'Rose-project');assert.equal(bundle.version,1);
 assert.equal(bundle.profile,doc.profile);assert.equal(bundle.seed,doc.seed);
 assert.deepEqual(Object.keys(bundle.rules).sort(),['combat','generation','infrastructure','schema']);
 assert.equal(bundle.rules.generation.hostility,doc.rules.generation.hostility);
 assert.equal(bundle.character.role,context.RoseCreator.role());

 // Rejected imports keep the visible project draft intact.
 const before=JSON.stringify([ids['project-name'].value,ids.seed.value,ids['engine-profile'].value,get('rule-generation-hostility').value,context.RoseCreator.read()]);
 const rejected=[
  [{...clone(doc),version:2},/version 1/],
  [{...clone(doc),rules:{generation:{population:900}}},/must be an integer from 2 to 40/],
  [{...clone(doc),cheats:true},/Unsupported project field/],
  [{...clone(doc),name:''},/needs a name/],
  [{...clone(doc),seed:'x'.repeat(81)},/oversized project seed/],
 ];
 for(const[payload,expected]of rejected){
  const text=JSON.stringify(payload);
  await ids['project-import'].onchange({target:{files:[{size:Buffer.byteLength(text),text:async()=>text}],value:'template.json'}});
  assert.match(ids['project-message'].textContent,expected);
  assert.equal(JSON.stringify([ids['project-name'].value,ids.seed.value,ids['engine-profile'].value,get('rule-generation-hostility').value,context.RoseCreator.read()]),before,'Rejected imports retain the project draft');
 }
 await ids['project-import'].onchange({target:{files:[{size:65537,text:async()=>'{}'}],value:'large.json'}});
 assert.match(ids['project-message'].textContent,/64 KiB/);

 // A valid import applies the world settings and the contained creation choices.
 const voice='Measured sentences from an imported project';
 const imported={...clone(doc),name:'Imported field',seed:'imported-seed',profile:'settlement',description:'A project carried in from another field record.',character:{...clone(bundle.character),voice}};
 const text=JSON.stringify(imported);
 await ids['project-import'].onchange({target:{files:[{size:Buffer.byteLength(text),text:async()=>text}],value:'Rose-project.json'}});
 assert.equal(ids['project-name'].value,'Imported field');
 assert.equal(ids.seed.value,'imported-seed');
 assert.equal(ids['engine-profile'].value,'settlement');
 assert.equal(get('rule-generation-population').value,imported.rules.generation.population);
 assert.equal(get('char-voice').value,voice,'The project character record is applied to creation');

 // Browser drafts round-trip through local storage only.
 await ids['project-save'].click();
 assert.match(ids['project-message'].textContent,/saved in this browser/);
 ids.seed.value='unsaved-seed';
 await ids['project-load'].click();
 assert.equal(ids.seed.value,'imported-seed');

 // The template state is editable and immediately used when a world is created.
 ids.seed.value='ui-project-seed';
 assert.equal(context.RoseProjects.bundle().seed,'ui-project-seed');
 ids.seed.value='';ids['project-name'].value='Untitled Rose project';
 ids['engine-profile'].value='balanced';ids['engine-profile'].onchange();
 console.log('PASS: project creation templates — server-published menu, starter apply, Rose-project v1 export, bounded rejected imports with draft retention, and browser draft reload.');
};
