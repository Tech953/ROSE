'use strict';
/* The game loads an exported Rose-survey as a display-only continental map. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..'),read=name=>fs.readFileSync(path.join(root,'static',name),'utf8'),sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));

function surface(){
 const ids={},drawn=[];
 const ctx=new Proxy({},{
  get:(target,key)=>key in target?target[key]:(key==='fillText'?((value)=>drawn.push(String(value))):(()=>{})),
  set:(target,key,value)=>(target[key]=value,true)
 });
 const node=id=>({id,textContent:'',value:'',hidden:false,children:[],dataset:{},files:null,getContext:()=>ctx,getBoundingClientRect:()=>({left:0,top:0,width:1000,height:1240})});
 for(const id of ['survey-canvas','survey-scale','survey-feature','survey-description','survey-approach','survey-approach-note','survey-source-link','survey-import','survey-import-status'])ids[id]=node(id);
 const document={getElementById:id=>{assert.ok(ids[id],'Missing DOM ID '+id);return ids[id];}};
 const RoseUI={options(select,values){select.children=values.map(([label,value])=>({textContent:label,value}));select.value=values[0]?.[1]||'';}};
 const context={console,document,RoseUI};
 context.window=context;
 vm.createContext(context);
 for(const file of ['survey-format.js','survey.js'])vm.runInContext(read(file),context,{filename:file});
 assert.ok(context.window.RoseSurveyFormat,'The shared format module is published on window');
 return {ids,drawn,context,RoseSurvey:context.window.RoseSurvey};
}
function exporter(){
 const context={window:{}};
 vm.createContext(context);
 for(const file of ['survey-format.js','survey-trace.js'])vm.runInContext(read(file),context,{filename:file});
 return context.window.RoseSurveyTrace;
}
const file=(value,{name='Rose-survey.json',size=Buffer.byteLength(JSON.stringify(value))}={})=>({name,size,text:async()=>JSON.stringify(value)});
const rejects=(action,pattern,label='expected rejection')=>{
 let error=null;
 try{action();}catch(caught){error=caught;}
 assert.ok(error,label);
 assert.ok(pattern.test(error.message),label+': '+error.message);
};

(async()=>{
 const legacy=JSON.parse(read('continental-survey.json'));
 const exported=exporter().fromLegacy(legacy);
 const withoutApproaches=JSON.parse(JSON.stringify(exported));
 for(const feature of withoutApproaches.features)delete feature.approach_landmark;
 const many=count=>{
  const features=Array.from({length:count},(_,index)=>{
   const feature=exported.features[index%exported.features.length];
   return {...feature,id:`copy-${index}-${feature.id}`,points:feature.points.map(point=>point.slice())};
  });
  return {...exported,features};
 };
 const register=[{id:'foothills',name:'FOOTHILL CUSP'},{id:'red_gate',name:'RED>GATE>'}];
 const {ids,drawn,context,RoseSurvey}=surface();

 assert.equal(RoseSurvey.data,null);
 const shipped=RoseSurvey.load(legacy);
 assert.equal(shipped.features.length,19);
 assert.equal(RoseSurvey.data.imported,false);
 assert.equal(ids['survey-feature'].children.length,19);
 assert.equal(ids['survey-feature'].value,legacy.features[0].id);
 assert.equal(ids['survey-source-link'].hidden,false);
 assert.match(ids['survey-approach-note'].textContent,/Selecting an approach/);
 RoseSurvey.choose('red-gate');
 assert.equal(ids['survey-approach'].hidden,false);
 assert.equal(ids['survey-approach'].textContent,'SELECT RED OBSERVATION APPROACH');
 RoseSurvey.choose('enact-hills');
 assert.equal(ids['survey-approach'].textContent,'SELECT FOOTHILL APPROACH');

 const fresh=surface();
 rejects(()=>fresh.RoseSurvey.loadExport(exported),/approach register is unavailable/,'An approach link cannot pass without the register');
 assert.equal(fresh.RoseSurvey.loadExport(withoutApproaches).features.length,19);
 assert.equal(fresh.ids['survey-source-link'].hidden,true);
 assert.match(fresh.ids['survey-approach-note'].textContent,/display only/i);
 assert.match(fresh.ids['survey-description'].textContent,/Drawing: \/continental-reference.jpg/);

 const failed=surface();
 failed.context.fetch=url=>Promise.resolve(url.includes('approaches')?{ok:false,json:async()=>[]}:{ok:true,json:async()=>legacy});
 failed.RoseSurvey.configure({selectApproach(){}});
 await sleep(20);
 rejects(()=>failed.RoseSurvey.loadExport(exported),/approach register is unavailable/,'A failed register blocks an approach-bearing import');
 assert.equal(failed.RoseSurvey.loadExport(withoutApproaches).features.length,19);

 const stale=surface();
 let failLegacy;
 const failedLegacy=new Promise((resolve,reject)=>{failLegacy=()=>reject(Error('offline'));});
 stale.context.fetch=url=>url.includes('approaches')?Promise.resolve({ok:true,json:async()=>register}):failedLegacy;
 stale.RoseSurvey.configure({selectApproach(){}});
 await sleep(20);
 await stale.RoseSurvey.importFile(file(exported));
 stale.RoseSurvey.choose('red-gate');
 const description=stale.ids['survey-description'].textContent;
 failLegacy();
 await sleep(20);
 assert.equal(stale.ids['survey-description'].textContent,description,'A late failed fetch does not overwrite the imported description');
 assert.equal(stale.RoseSurvey.data.features.length,19);

 const calls=[];
 let releaseLegacy;
 const legacyResponse=new Promise(resolve=>{releaseLegacy=()=>resolve({ok:true,json:async()=>legacy});});
 context.fetch=url=>url.includes('approaches')?Promise.resolve({ok:true,json:async()=>register}):legacyResponse;
 RoseSurvey.configure({selectApproach:id=>calls.push(id)});
 await sleep(20);
 assert.equal(RoseSurvey.data.features.length,19);
 const early=await RoseSurvey.importFile(file(exported));
 assert.equal(early.features.length,19);
 assert.match(ids['survey-approach-note'].textContent,/display only/i);
 assert.equal(ids['survey-source-link'].hidden,true);
 assert.match(ids['survey-description'].textContent,/Drawing: \/continental-reference.jpg/);
 releaseLegacy();
 await sleep(20);
 assert.equal(RoseSurvey.data,early,'A late shipped-survey fetch does not replace an import');

 RoseSurvey.choose('red-gate');
 assert.equal(ids['survey-approach'].hidden,true,'An imported survey offers no approach control');
 assert.match(ids['survey-description'].textContent,/Recorded approach: red_gate \(not applied/);
 ids['survey-approach'].onclick();
 RoseSurvey.choose('enact-hills');
 ids['survey-approach'].onclick();
 assert.deepEqual(calls,[],'Imported approach links never reach the route callback');
 assert.ok(drawn.some(line=>line.includes('EXPORTED ROSE-SURVEY / DISPLAY ONLY')),'The imported canvas says it is display only');

 const imported=RoseSurvey.loadExport(exported);
 assert.equal(imported.imported,true);
 assert.equal(RoseSurvey.data.features.length,19);
 assert.match(ids['survey-scale'].textContent,/Continental percept/);
 assert.equal((await RoseSurvey.importFile(file(exported))).features.length,19);

 const previous=RoseSurvey.data,selection=ids['survey-feature'].value;
 await assert.rejects(()=>RoseSurvey.importFile(file({...exported,features:[]})),/1-200 features/);
 assert.equal(RoseSurvey.data,previous,'A rejected import leaves the current map in place');
 assert.equal(ids['survey-feature'].value,selection);
 let readOversized=false;
 await assert.rejects(()=>RoseSurvey.importFile({name:'large.json',size:4*1024*1024+1,text:async()=>{readOversized=true;return '{}';}}),/4 MiB/);
 assert.equal(readOversized,false,'An oversized file is refused before it is read');
 assert.equal((await RoseSurvey.importFile({name:'exact.json',size:4*1024*1024,text:async()=>JSON.stringify(exported)})).features.length,19);
 await assert.rejects(()=>RoseSurvey.importFile({name:'broken.json',size:1,text:async()=>'{'}),/not valid JSON/);

 RoseSurvey.loadExport(many(200));
 assert.equal(RoseSurvey.data.features.length,200);
 rejects(()=>RoseSurvey.loadExport(many(201)),/1-200 features/,'more than 200 features');
 assert.equal(RoseSurvey.data.features.length,200);

 const reject=(label,mutate,pattern)=>{
  const raw=JSON.parse(JSON.stringify(exported));
  mutate(raw);
  rejects(()=>RoseSurvey.loadExport(raw),pattern,label);
 };
 reject('wrong format',raw=>{raw.format='Stem-survey';},/version 1/);
 reject('boolean version',raw=>{raw.version=true;},/version 1/);
 reject('forged root route',raw=>{raw.route='foothills';},/Unexpected survey field: route/);
 reject('metric transform',raw=>{raw.scale.metric_transform='1 px = 1 km';},/metric transform/);
 reject('forged feature route',raw=>{raw.features[0].route='foothills';},/Unexpected feature field: route/);
 reject('non-normalized point',raw=>{const feature=raw.features.find(value=>value.geometry==='point');feature.points=[[1.2,0.5]];},/point 1 x must be a number from 0 to 1/);
 reject('sixty-five point polygon',raw=>{const feature=raw.features.find(value=>value.geometry==='polygon');feature.points=Array.from({length:65},(_,index)=>[index/100,0.5]);},/needs 3-64 points/);
 reject('unknown kind',raw=>{raw.features[0].kind='plain';},/Feature kind must be one of/);
 reject('duplicate id',raw=>{raw.features[1].id=raw.features[0].id;},/Duplicate feature id/);
 reject('approach on a non-anchor',raw=>{raw.features[0].approach_landmark='foothills';},/Only an anchor/);
 reject('unknown approach',raw=>{raw.features.find(feature=>feature.kind==='anchor').approach_landmark='nowhere';},/Unknown approach landmark: nowhere/);
 reject('empty feature list',raw=>{raw.features=[];},/1-200 features/);
 assert.equal(RoseSurvey.data.features.length,200,'Every rejected document leaves the current map in place');

 RoseSurvey.load(legacy);
 assert.equal(ids['survey-source-link'].hidden,false);
 assert.match(ids['survey-approach-note'].textContent,/Selecting an approach/);
 calls.length=0;
 RoseSurvey.choose('red-gate');
 ids['survey-approach'].onclick();
 RoseSurvey.choose('enact-hills');
 ids['survey-approach'].onclick();
 assert.deepEqual(calls,['red_gate','foothills'],'The shipped survey keeps both established approaches');

 calls.length=0;
 const input=ids['survey-import'];
 input.files=[file(exported)];
 input.value='C:\\maps\\Rose-survey.json';
 await input.onchange({target:input});
 assert.equal(input.value,'');
 assert.match(ids['survey-import-status'].textContent,/Loaded 19 features from Rose-survey.json/);
 assert.match(ids['survey-import-status'].textContent,/Reload restores the supplied survey/);
 assert.equal(ids['survey-source-link'].hidden,true);
 assert.match(ids['survey-approach-note'].textContent,/display only/i);
 RoseSurvey.choose('red-gate');
 ids['survey-approach'].onclick();
 assert.deepEqual(calls,[],'The page import cannot select a destination');
 input.files=[{name:'bad.json',size:2,text:async()=>'{'}];
 await input.onchange({target:input});
 assert.match(ids['survey-import-status'].textContent,/Import rejected: Survey is not valid JSON/);
 assert.equal(RoseSurvey.data.features.length,19,'A rejected page import leaves the current map in place');
 assert.equal(ids['survey-source-link'].hidden,true,'A rejected page import keeps the imported view');

 console.log('PASS: game Rose-survey import — register-gated validation, display-only panel, 4 MiB and 200-feature limits, rejected imports keep the map, late host fetch cannot replace an import, and both shipped approaches remain.');
})().catch(error=>{console.error(error);process.exitCode=1;});
