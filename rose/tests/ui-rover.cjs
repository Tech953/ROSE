/* A real crossed rover must surface as an actionable field encounter. */
'use strict';
const assert=require('node:assert/strict'),{execFileSync}=require('node:child_process'),path=require('node:path');
module.exports=async function({base,tmp,setupInterface,root}){
 const script=`
import json, world, geography
w=world.new_world('ui-rover')
p=world.add_player(w,'Rover witness','NanoClad Scout')
w.update(code='UIROVER',started=True)
x,y=p['pos']
for direction,(dx,dy) in world.DIRS.items():
    destination=[x+dx,y+dy]
    if geography.info(*destination)['passable']: break
sector=world.visit(w,*destination)
sector['shelter']=max(1,sector.get('shelter',0));sector['threat']=None
w['rules']['generation']['hostility']=100
for tick in range(120):
    if world.rng(w['seed'],'roam',sector['x'],sector['y'],tick).randrange(100)<50:
        w['tick']=tick;break
world.act(w,p,dict(action='move',target=direction))
print(json.dumps(world.snapshot(w,p)))
`;
 const snapshot=JSON.parse(execFileSync(process.env.PYTHON||'python3',['-c',script],{cwd:root,encoding:'utf8'}));
 assert.ok(snapshot.threat&&!snapshot.threat.resolved,'The crossed rover is present');
 const rig=setupInterface(base,tmp),{context,ids}=rig;
 for(let n=0;n<200&&!(context.RoseCreator.ready&&ids['engine-fields'].querySelectorAll('input').length===23);n++)await new Promise(r=>setTimeout(r,10));
 assert.ok(context.RoseCreator.ready&&ids['engine-fields'].querySelectorAll('input').length===23,'The field shell is ready');
 context.RoseField.render(snapshot);
 assert.equal(ids['field-combat-controls'].hidden,false,'A crossed rover exposes combat controls');
 assert.equal(ids.engage.hidden,false,'Engage remains available before the first turn');
 context.RoseField.select({type:'unit',id:'threat'});
 assert.match(ids['field-selection'].textContent,new RegExp(snapshot.threat.name.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')),'The threat is selectable in the field list');
 console.log('PASS: crossed rover — real snapshot, field selection and engage controls; full browser layout not tested.');
};
