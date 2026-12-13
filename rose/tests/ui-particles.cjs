/* A separate live-host expedition exercises the usable client flow end to end. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function find(node,predicate){if(predicate(node))return node;for(const child of node.children||[]){const hit=find(child,predicate);if(hit)return hit;}return null;}
async function creationReady(rig){
 for(let i=0;i<1000;i++){
  if(rig.context.RoseCreator.ready&&rig.ids['engine-fields'].querySelectorAll('input').length===23)return;
  await new Promise(resolve=>setTimeout(resolve,10));
 }
 assert.fail('Character creation and all 23 engine controls must finish loading: '+rig.ids.error.textContent);
}
const STALE='The world changed. Review the new state and submit your action again; nothing was spent.';
function resubmitAfterHostUpdate(rig){
 // The host clock can advance the revision between the page's last state and
 // its next request. The host applies none of a refused request, so read the
 // current revision and submit that same request once, as the page asks a
 // player to do. No check is bypassed: the retried request is revision-checked.
 const native=rig.context.fetch;
 rig.context.fetch=async(url,options={})=>{
  const body=options.body?JSON.parse(options.body):null,response=await native(url,options);
  if(!body||!Number.isSafeInteger(body.revision)||response.status!==400)return response;
  let payload=null;try{payload=await response.clone().json();}catch{}
  if(payload?.error!==STALE)return response;
  const fresh=await native('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code:body.code,token:body.token,op:'state'})}).then(r=>r.json());
  console.log('RESUBMIT: '+body.op+' from revision '+body.revision+' at revision '+fresh.revision+' (a host update changed the world; nothing was spent).');
  return native(url,{...options,body:JSON.stringify({...body,revision:fresh.revision})});
 };
}
module.exports=async({base,tmp,setupInterface,canvasModule,root})=>{
 const prepared=(...args)=>{const rig=setupInterface(...args);resubmitAfterHostUpdate(rig);return rig;};
 const build=prepared(base,tmp),br=()=>vm.runInContext('state',build.context);
 await creationReady(build);build.ids.name.value='Builder';build.ids.seed.value='construction-ui';build.context.document.getElementById('rule-generation-hostility').value=0;await build.ids['join-form'].requestSubmit();await build.ids.start.click();assert.equal(await vm.runInContext('action',build.context)('act',{text:'salvage'}),true);
 build.ids['construction-kind'].value='shelter';build.ids['construction-kind'].onchange();const site=br().scene.lifecycle.candidates.find(n=>!n.reason);assert.ok(site);build.ids['construction-site'].value=site.pos.join(',');build.ids['construction-site'].onchange();const scrap=br().me.inventory.scrap,count=br().scene.infrastructure.nodes.length;
 assert.equal(build.ids['construction-plan'].disabled,false,build.ids['construction-plan'].dataset.blockReason);assert.equal(await build.ids['construction-plan'].click(),true,build.ids.error.textContent);assert.equal(br().me.inventory.scrap,scrap-5);const job=br().scene.lifecycle.projects.find(n=>n.stage==='foundation');assert.ok(job);assert.equal(br().scene.tiles[site.pos.join(',')].passable,false);
 for(let i=0;i<5;i++){build.context.RoseField.select({type:'project',id:job.id});const work=find(build.ids['field-selection-actions'],n=>n.tagName==='BUTTON'&&n.textContent==='WORK ONE STEP');assert.ok(work);assert.equal(await work.click(),true,build.ids.error.textContent);}
 assert.equal(br().scene.infrastructure.nodes.length,count+1);assert.equal(br().scene.lifecycle.projects.find(n=>n.id===job.id).stage,'complete');assert.equal(br().scene.infrastructure.nodes.find(n=>n.pos.join(',')===site.pos.join(',')).kind,'shelter');await build.ids.disconnect.click();
 const {context,ids}=prepared(base,tmp),read=()=>vm.runInContext('state',context),act=text=>vm.runInContext('action',context)('act',{text});
 await creationReady({context,ids});ids.name.value='Particle Explorer';ids.seed.value='particle-ui';context.document.getElementById('rule-generation-hostility').value=0;await ids['join-form'].requestSubmit();assert.equal(ids.game.hidden,false);await ids.start.click();
 const travel=async id=>{assert.equal(await vm.runInContext('action',context)('act',{intent:{action:'goto',target:id}}),true,ids.error.textContent);for(const deadline=performance.now()+60000;read().atlas.navigation.status==='traveling'&&performance.now()<deadline;){await new Promise(r=>setTimeout(r,200));await vm.runInContext('poll()',context);}assert.equal(read().atlas.navigation.status,'arrived',ids.error.textContent);assert.equal(await vm.runInContext('action',context)('act',{intent:{action:'enter_location',target:''}}),true);};
 await act('salvage');await act('salvage');await travel('blackdot');assert.equal(await act('register'),true,ids.error.textContent);await travel('thorns');
 assert.equal(await ids['void-prepare'].click(),true,ids.error.textContent);assert.equal(read().particles.percept.immunix,2);
 const anchor=read().me.pos.slice();assert.equal(await ids['void-enter'].click(),true,ids.error.textContent);assert.equal(ids['rose-field'].hidden,true);assert.equal(ids['atlas-panel'].hidden,true);assert.equal(ids['void-record'].hidden,false);assert.equal(ids['open-world'].disabled,true);assert.match(read().scene.lifecycle.work_reason,/void trace/);assert.equal(ids['particle-excite'].disabled,true);assert.match(ids['environment-summary'].textContent,/RETAINED BASELINE ANCHOR/);
 assert.equal(await ids['void-2'].click(),true,ids.error.textContent);assert.equal(read().particles.percept.path.join(','),'2');assert.equal(read().particles.percept.immunix,0);assert.equal(ids['void-0'].disabled,true,'Exhausted supplies prevent outward travel');assert.equal(ids['void-return'].disabled,false,'Return remains available');assert.equal(read().me.pos.join(','),anchor.join(','));
 if(canvasModule){context.RoseParticulate.draw();fs.writeFileSync(path.join(root,'docs/Rose-void-preview.png'),ids['particle-canvas'].bitmap.toBuffer('image/png'));}
 await vm.runInContext('poll()',context); // Preview encoding may span an autonomous host pulse.
 assert.equal(await ids['void-return'].click(),true,ids.error.textContent);assert.equal(read().particles.percept.address,null);assert.equal(ids['rose-field'].hidden,false);
 const raw={format:'aurora-strata',version:'1.0.0',evidence:'reference '.repeat(7500),state:{objects:[{id:'ui-source',name:'Imported observation',mass:2,charge:.3,frequency:1,phase:0,element:'physical',polarity:'matter',matterType:'normal',position:{x:50,y:60},velocity:{x:0,y:0}}]}};
 const serialized=JSON.stringify(raw);assert.ok(Buffer.byteLength(serialized)>65536);ids['particle-import'].files=[{size:Buffer.byteLength(serialized),text:async()=>serialized}];await ids['particle-import'].onchange();assert.equal(ids['particle-import-apply'].disabled,true,'An active clock cannot import');await ids.pause.click();assert.equal(ids['particle-import-apply'].disabled,false);assert.equal(await ids['particle-import-apply'].click(),undefined);
 assert.equal(read().particles.objects.length,13,ids.error.textContent);assert.ok(read().particles.objects.some(n=>n.lineage.source_id==='ui-source'));assert.ok(ids['particle-import-note'].textContent.startsWith('Imported'));
 const before=JSON.stringify(read()),target=ids['particle-object'].value,one=await vm.runInContext('api',context)('particle_export',{target});assert.equal(one.state.objects.length,1);assert.equal(one.state.objects[0].id,target);
 const session=JSON.parse(context.sessionStorage.getItem('rose-session')),limited=await fetch(base+'/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...session,op:'particle_export',padding:'x'.repeat(70000)})});assert.equal(limited.status,400);assert.match((await limited.json()).error,/64 KiB/,'The larger import threshold does not expand ordinary requests');
 const full=canvasModule&&ids['particle-canvas'].bitmap.toBuffer('image/png');await ids['particle-isolate'].click();assert.equal(ids['particle-isolate'].attrs['aria-pressed'],'true');if(canvasModule)assert.notDeepEqual(ids['particle-canvas'].bitmap.toBuffer('image/png'),full,'Isolated potential is derived from the selected object');await ids['particle-export-one'].click();await ids['particle-isolate'].click();assert.equal(JSON.stringify(read()),before,'Instrument isolation and export do not alter the world');
 const revision=read().revision,cred=read().me.credentials.join(',');ids['particle-import'].files=[{size:500,text:async()=>JSON.stringify(raw)}];await ids['particle-import'].onchange();await ids['particle-import-apply'].click();assert.match(ids.error.textContent,/already|duplicate|identity/);assert.equal(read().revision,revision);assert.equal(read().particles.objects.length,13);assert.equal(read().me.credentials.join(','),cred);
 await ids.disconnect.click();
 const rig=prepared(base,tmp),rr=()=>vm.runInContext('state',rig.context);
 await creationReady(rig);rig.ids.name.value='Light Explorer';rig.ids.seed.value='optics-ui';rig.context.document.getElementById('rule-generation-hostility').value=0;await rig.ids['join-form'].requestSubmit();await rig.ids.start.click();
 const staleRead=await vm.runInContext('api',rig.context)('act',{revision:rr().revision-1,text:'look'});assert.equal(staleRead.result.intent.action,'look','A host update resubmits the same action once');assert.ok(staleRead.state.revision>rr().revision,'The resubmitted action applied to the current revision');await vm.runInContext('poll()',rig.context);
 assert.equal(rig.ids['resonance-tune'].disabled,true,'A workshop must be physically approached before tuning');
 const workshop=rr().scene.infrastructure.nodes.find(n=>n.kind==='workshop');assert.ok(workshop);const field=rig.context.RoseField,chosen=label=>find(rig.ids['field-selection-actions'],n=>n.tagName==='BUTTON'&&n.textContent===label),setting=(name,menu=false)=>find(rig.ids[menu?'field-menu-actions':'field-selection-actions'],n=>n.tagName==='SELECT'&&n.dataset.opticalSetting===name);
 field.select({type:'structure',id:workshop.id});assert.equal(chosen('TUNE SPECTRUM').disabled,true);assert.equal(chosen('EXCITE / 1 PUBLIC POWER').disabled,true);assert.equal(rig.ids['particle-excite'].disabled,true,'Inspector uses the same physical guard');
 const tick=rr().tick,inputBeforeRead=rr().particles.photonics.input_energy;await chosen('READ RESONANCE').click();assert.equal(rr().tick,tick);assert.equal(rr().particles.photonics.input_energy,inputBeforeRead);assert.equal(rr().me.last_check.skill,'light');assert.match(rig.ids.result.textContent,/shared field resonance/);
 const internalAction=async(action,target='')=>{const result=await vm.runInContext('api',rig.context)('act',{revision:rr().revision,intent:{action,target}});await vm.runInContext('poll()',rig.context);return result;};
 const record=()=>vm.runInContext('api',rig.context)('vrex_export');
 const assertInternal=()=>{assert.equal(rr().particles.vrex,undefined);assert.equal(rr().particles.research,undefined);assert.equal(rr().particles.photonics.research_runs,undefined);assert.equal(chosen('AUDIT SYSTEMS LEDGER'),null);assert.equal(chosen('TEST VREX SYSTEMS'),null);assert.doesNotMatch(rr().help,/vrex|audit resonance/i);for(const id of ['vrex-system','vrex-canvas','vrex-tests','resonance-research','research-summary'])assert.equal(rig.ids[id],undefined);};
 assertInternal();await internalAction('particle_audit',workshop.id);assert.equal(rr().tick,tick);const coldExport=await vm.runInContext('api',rig.context)('research_export');assert.equal(coldExport.record.energy_audit.status,'EMPTY');assert.equal(coldExport.record.workshop,workshop.id);assert.equal(coldExport.record.source.pages,12);assertInternal();
 const coldAudit=JSON.stringify(rr());await vm.runInContext('api',rig.context)('research_export');assert.equal(JSON.stringify(rr()),coldAudit,'Off-screen audit export has no client mutation');
 const proposal=await fetch(base+'/vrex-reference.pdf');assert.equal(proposal.status,200);assert.match(proposal.headers.get('content-type'),/application\/pdf/);const proposalBytes=Buffer.from(await proposal.arrayBuffer());assert.equal(proposalBytes.length,674752);assert.equal(proposalBytes.subarray(0,5).toString(),'%PDF-');
 setting('band').value='jade';setting('band').onchange();setting('mode').value='boundary';setting('mode').onchange();field.select({type:'structure',id:rr().scene.infrastructure.nodes.find(n=>n.kind==='water').id});field.select({type:'structure',id:workshop.id});assert.equal(setting('band').value,'jade');assert.equal(setting('mode').value,'boundary','Draft belongs to the selected workshop');
 await rig.ids['field-context'].click();await rig.ids['field-menu-skill'].click();assert.equal(setting('band',true).value,'jade');setting('mode',true).focus();let prevented=false;rig.ids['field-menu'].onkeydown({key:'ArrowDown',preventDefault(){prevented=true;}});assert.equal(prevented,false,'Menu navigation preserves native select keys');
 setting('band',true).value='cyan';setting('band',true).onchange();setting('mode',true).value='alternating';setting('mode',true).onchange();assert.equal(setting('band').value,'cyan','Menu and selection controls share one draft');assert.equal(setting('mode').value,'alternating');await vm.runInContext('poll()',rig.context);assert.equal(setting('mode',true).value,'alternating','Polling retains the menu draft');assert.equal(rig.context.document.activeElement.dataset.opticalSetting,'mode','Polling retains selector focus');await rig.ids['field-menu-close'].click();
 assert.equal(await rig.ids['walk-path'].click(),undefined);assert.equal(rr().scene.infrastructure.nodes.find(n=>n.id===workshop.id).adjacent,true);
 rig.ids['resonance-band'].value='cyan';rig.ids['resonance-mode'].value='alternating';rig.ids['resonance-mode'].onchange();rig.context.RoseParticulate.render(rr());assert.equal(rig.ids['resonance-mode'].value,'alternating','Polling preserves a pending tuning selection');
 assert.equal(rig.ids['resonance-tune'].disabled,false,rig.ids['resonance-tune'].dataset.blockReason);assert.equal(chosen('TUNE SPECTRUM').disabled,false);await chosen('TUNE SPECTRUM').click();assert.equal(rr().particles.photonics.mode,'alternating',rig.ids.error.textContent);assert.equal(rr().particles.photonics.source_node,workshop.id);assert.equal(rr().me.last_check.skill,'light');assert.equal(rr().me.last_action.target,workshop.id+'|cyan:alternating');
 for(let i=0;i<12&&rr().scene.infrastructure.stores.power<1;i++)assert.equal(await vm.runInContext('action',rig.context)('act',{text:'wait'}),true,rig.ids.error.textContent);
 const input=rr().particles.photonics.input_energy;await rig.ids['field-context'].click();await rig.ids['field-menu-use'].click();const excite=find(rig.ids['field-menu-actions'],n=>n.tagName==='BUTTON'&&n.textContent==='EXCITE / 1 PUBLIC POWER');assert.equal(await excite.click(),true,rig.ids.error.textContent);assert.equal(rr().particles.photonics.input_energy,input+1);assert.ok(rr().particles.photonics.energy>0);assert.ok(Math.abs(rr().particles.photonics.balance_error)<1e-10);assert.equal(rr().me.last_action.target,workshop.id);
 for(let i=0;i<5;i++)assert.equal(await vm.runInContext('action',rig.context)('act',{text:'wait'}),true,rig.ids.error.textContent);
 rig.context.RoseParticulate.draw();assert.match(rig.ids['resonance-summary'].textContent,/CYAN \/ ALTERNATING/);assert.match(rig.ids['resonance-summary'].textContent,/BALANCE ERROR/);
 const reference=await fetch(base+'/resonance-reference.jpg');assert.equal(reference.status,200);assert.match(reference.headers.get('content-type'),/image\/jpeg/);assert.equal((await reference.arrayBuffer()).byteLength,9833);
 if(canvasModule){const native=canvasModule.createCanvas(800,770),drawing=native.getContext('2d');drawing.fillStyle='#0c171d';drawing.fillRect(0,0,800,770);drawing.drawImage(rig.ids['particle-canvas'].bitmap,0,0);drawing.drawImage(rig.ids['resonance-canvas'].bitmap,0,420);drawing.fillStyle='#b6c5c2';drawing.font='13px Courier New';rig.ids['resonance-summary'].textContent.split('\n').forEach((line,i)=>drawing.fillText(line,22,722+i*15));fs.writeFileSync(path.join(root,'docs/Rose-resonance-preview.png'),native.toBuffer('image/png'));}
 assert.equal(await chosen('TOGGLE SCOPE').click(),true,rig.ids.error.textContent);assert.equal(rr().particles.photonics.energy,0);assert.equal(rr().particles.photonics.source_node,workshop.id);assert.equal(chosen('EXCITE / 1 PUBLIC POWER').disabled,true);assert.equal(rig.ids['particle-excite'].disabled,true);assert.equal(rr().particles.photonics.exposure,0);
 const repairScrap=rr().me.inventory.scrap;assert.equal(await chosen('REPAIR / 1 SCRAP').click(),true,rig.ids.error.textContent);assert.equal(rr().me.inventory.scrap,repairScrap-1);assert.equal(rr().particles.photonics.energy,0);assert.equal(rr().particles.photonics.input_energy,input+1);
 assert.equal(await chosen('TOGGLE SCOPE').click(),true,rig.ids.error.textContent);assert.equal(rr().particles.photonics.energy,0,'Restoring scope does not recreate spent energy');
 for(let i=0;i<12&&rig.ids['particle-excite'].disabled;i++)assert.equal(await vm.runInContext('action',rig.context)('act',{text:'wait'}),true,rig.ids.error.textContent);
 assert.equal(await rig.ids['particle-excite'].click(),true,rig.ids.error.textContent);assert.equal(rr().particles.photonics.input_energy,input+2);assert.ok(rr().particles.photonics.energy>0);assert.equal(rr().particles.photonics.mode,'alternating');
 await internalAction('particle_audit',workshop.id);const paidExport=await vm.runInContext('api',rig.context)('research_export');assert.equal(paidExport.record.energy_audit.status,'PASS');assert.ok(paidExport.record.gates.every(g=>g.status==='NOT RUN'));assertInternal();
 assert.equal(await chosen('QUENCH RESONANCE').click(),true,rig.ids.error.textContent);assert.equal(rr().particles.photonics.energy,0);assert.equal(rig.ids['resonance-quench'].disabled,true);assert.equal(chosen('QUENCH RESONANCE').disabled,true);assert.ok(Math.abs(rr().particles.photonics.balance_error)<1e-10);
 // Internal physics still runs through the authoritative host while no game
 // screen requests or draws its histories. Developer requests observe separately.
 await internalAction('vrex_configure',workshop.id+'|returned');let system=await record();assert.equal(system.state.preset,'returned');assert.equal(system.state.states.length,12);
 await internalAction('vrex_stimulus',workshop.id+'|0.42:1.9');system=await record();assert.equal(system.state.parameters.force,.42);assert.equal(system.state.parameters.drive_omega,1.9);
 for(let i=0;i<12&&rr().scene.infrastructure.stores.power<1;i++)assert.equal(await vm.runInContext('action',rig.context)('act',{text:'wait'}),true,rig.ids.error.textContent);
 await internalAction('vrex_pump',workshop.id);system=await record();assert.equal(system.energy.status,'PASS');assert.equal(system.state.ledger.input,1);assert.ok(system.state.ledger.drive>0);assert.ok(system.state.ledger.load>0);assertInternal();
 const time=system.state.time,observations=system.state.observations.length;assert.equal(await vm.runInContext('action',rig.context)('act',{text:'wait'}),true,rig.ids.error.textContent);system=await record();assert.ok(system.state.time>time);assert.ok(system.state.observations.length>observations,'Ordinary play advances hidden measurement tracking');assertInternal();
 await internalAction('vrex_perturb',workshop.id);system=await record();assert.equal(system.state.topology_events,1);
 // An autonomous pulse can land inside this read-only comparison. Repeat the
 // measurement only when the host clock advanced; a diagnostic that advances
 // the tick itself still fails every attempt.
 let liveBeforeTest,afterTest;
 for(let attempt=0;attempt<3;attempt++){
  liveBeforeTest=await record();await internalAction('vrex_diagnose',workshop.id);afterTest=await record();
  if(afterTest.tick===liveBeforeTest.tick)break;
 }
 system=afterTest;assert.equal(afterTest.tick,liveBeforeTest.tick,'Off-screen tests do not advance the world clock');assert.deepEqual({...afterTest.state,diagnostics:null,diagnostic_serial:0},{...liveBeforeTest.state,diagnostics:null,diagnostic_serial:0},'Off-screen tests retain live physics state');
 const vd=system.state.diagnostics;assert.equal(vd.convergence.status,'PASS');assert.ok(vd.convergence.refinement_ratio>4);assert.equal(vd.topology.status,'PASS');assert.equal(vd.load.status,'PASS');assert.equal(vd.order.status,'NOT DETECTED');assert.equal(vd.laboratory.status,'NOT RUN');assertInternal();
 const beforeVrexExport=JSON.stringify(rr());await record();assert.equal(JSON.stringify(rr()),beforeVrexExport);
 await internalAction('vrex_stop',workshop.id);system=await record();assert.equal(system.energy.stored,0);assert.equal(system.energy.status,'PASS');
 await internalAction('vrex_expand',workshop.id);system=await record();assert.equal(system.state.states.length,14);assert.notEqual(system.state.diagnostics.configuration_hash,undefined);assertInternal();
 // Ordinary workshop hardware uses hidden physics without adding instruments.
 assert.equal(await chosen('FIT PUMP / 2 SCRAP').click(),true,rig.ids.error.textContent);
 let mechanical=await vm.runInContext('api',rig.context)('physics_export');assert.equal(mechanical.state.application,'pump');assert.equal(mechanical.energy.transfer,0);
 for(let i=0;i<12&&rr().scene.infrastructure.stores.power<1;i++)assert.equal(await vm.runInContext('action',rig.context)('act',{text:'wait'}),true,rig.ids.error.textContent);
 assert.equal(await chosen('OPERATE MACHINE / 1 PUBLIC POWER').click(),true,rig.ids.error.textContent);
 mechanical=await vm.runInContext('api',rig.context)('physics_export');assert.ok(mechanical.energy.transfer>0);assert.equal(mechanical.energy.status,'PASS');assert.ok(mechanical.state.solver.time>0);
 assert.equal('mechanism' in rr().particles,false);assertInternal();
 const mechanicalTime=mechanical.state.solver.time;assert.equal(await vm.runInContext('action',rig.context)('act',{text:'wait'}),true,rig.ids.error.textContent);
 mechanical=await vm.runInContext('api',rig.context)('physics_export');assert.ok(mechanical.state.solver.time>mechanicalTime);assert.equal(mechanical.energy.status,'PASS');
 const beforeMechanicalExport=JSON.stringify(rr());await vm.runInContext('api',rig.context)('physics_export');assert.equal(JSON.stringify(rr()),beforeMechanicalExport);
 assert.equal(await chosen('DISENGAGE MACHINE').click(),true,rig.ids.error.textContent);mechanical=await vm.runInContext('api',rig.context)('physics_export');assert.equal(mechanical.state.engaged,false);assert.equal(mechanical.energy.mechanism.stored,0);assert.equal(mechanical.energy.status,'PASS');assertInternal();
 await rig.ids.disconnect.click();
 console.log('PASS: particle/construction/optics/VREX live-host flow — void return, construction, guarded imports, source controls, outage/repair, paid restart, hidden physics records, tracked IDs, off-screen diagnostics/export, dissipative stop, graph extension, fitted pump operation, conserved downstream work, ordinary-play motion and machine disengagement.');
};
