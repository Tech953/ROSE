'use strict';
/* A Rose-survey is displayed as source-local geometry. It adds no route,
   selects no destination and changes no saved world. The Rose-survey v1 rules
   are shared with the trace page in survey-format.js. */
window.RoseSurvey=(()=>{
 const get=id=>document.getElementById(id),canvas=get('survey-canvas'),ctx=canvas.getContext('2d'),project=p=>[70+p[0]*860,46+p[1]*1147];
 const format=window.RoseSurveyFormat;
 if(!format)throw Error('The shared Rose-survey format module is missing.');
 const FORMAT=format.FORMAT,MAX_BYTES=4*1024*1024;
 const COLORS={forest:'#405946',settlement:'#747566',ridge:'#6e544c',water:'#304d59',channel:'#7d9aaa',anchor:'#ecd9aa',monument:'#c1a99c'};
 const APPROACH_LABELS={foothills:'FOOTHILL',red_gate:'RED OBSERVATION'};
 let data=null,selected=null,hooks=null,imported=false,knownApproaches=null,registerPromise=null,loadStamp=0;

 function fromExport(raw){
  const {drawing,...document}=format.check(raw,knownApproaches,{requireRegister:true});
  return {...document,imported:true,source_image:drawing};
 }
 function legacy(value){
  if(value?.schema!==1||!Array.isArray(value.features)||!value.features.length||value.features.length>format.MAX_FEATURES)throw Error('Invalid continental survey.');
  const ids=new Set();
  for(const feature of value.features){
   if(typeof feature.id!=='string'||!feature.id||ids.has(feature.id)||!['polygon','point'].includes(feature.geometry)||!Array.isArray(feature.points)||!feature.points.length||
    (feature.geometry==='point'&&feature.points.length!==1)||(feature.geometry==='polygon'&&(feature.points.length<3||feature.points.length>format.MAX_POLYGON))||
    feature.points.some(point=>!Array.isArray(point)||point.length!==2||point.some(value=>!Number.isFinite(value)||value<0||value>1)))throw Error('Invalid continental survey feature.');
   ids.add(feature.id);
  }
  return {...value,imported:false};
 }
 function scaleText(scale={}){
  const parts=[scale.comparison,scale.planetary_context].filter(Boolean);
  const detail=[scale.percept,scale.boundary].filter(Boolean).join(' / ');
  if(detail)parts.push(detail.replace(/\.$/,'')+'.');
  if(scale.monuments)parts.push(scale.monuments);
  if(scale.boundary_note)parts.push(scale.boundary_note);
  return parts.join(' ');
 }
 function apply(next){
  data=next;imported=!!next.imported;selected=next.features[0].id;
  get('survey-approach-note').textContent=next.imported?'Imported survey is display only. Recorded approach links are not applied; use the route atlas separately.':'Selecting an approach prepares the route selector above. Press TRAVEL TO DESTINATION to begin. Other drawn forms have no established route yet.';
  get('survey-source-link').hidden=!!next.imported;
  RoseUI.options(get('survey-feature'),next.features.map(feature=>[feature.name+' · '+(feature.kind==='anchor'?'CONFIRMED REGION':'INTERPRETED'),feature.id]));
  get('survey-feature').value=selected;
  const line=scaleText(next.scale);
  get('survey-scale').textContent=(next.imported?next.title+(line?' — '+line:''):line||next.title)||'';
  describe();draw();
 }
 function load(value){
  const next=value?.format===FORMAT?fromExport(value):legacy(value);
  loadStamp++;apply(next);return next;
 }
 function loadExport(value){const next=fromExport(value);loadStamp++;apply(next);return next;}
 async function importFile(file){
  loadStamp++;
  if(!file)throw Error('Choose a Rose-survey JSON file.');
  if(Number(file.size)>MAX_BYTES)throw Error('Survey files are limited to 4 MiB.');
  const raw=await file.text();
  if(typeof raw!=='string')throw Error('The survey file could not be read.');
  if(raw.length>MAX_BYTES)throw Error('Survey files are limited to 4 MiB.');
  let value;
  try{value=JSON.parse(raw);}catch(error){throw Error('Survey is not valid JSON: '+error.message);}
  if(value?.features?.some(feature=>feature.approach_landmark))await registerPromise;
  return loadExport(value);
 }
 function status(value,error=false){const node=get('survey-import-status');node.textContent=value;node.dataset.error=String(!!error);}
 function describe(){
  if(!data)return;
  const feature=data.features.find(candidate=>candidate.id===selected),lines=[];
  if(feature){
   if(feature.description)lines.push(feature.description);
   lines.push('Confidence: '+feature.confidence);
   if(feature.aliases?.length)lines.push('Supplied aliases: '+feature.aliases.join(', '));
   if(data.imported&&feature.approach_landmark)lines.push('Recorded approach: '+feature.approach_landmark+' (not applied; an imported survey is display only).');
   if(data.imported&&data.source_image?.url)lines.push('Drawing: '+data.source_image.url);
   if(data.imported&&data.source)lines.push('Source: '+data.source);
  }
  get('survey-description').textContent=lines.join('\n');
  get('survey-approach').hidden=imported||!feature?.approach_landmark;
  if(!imported&&feature?.approach_landmark)get('survey-approach').textContent='SELECT '+(APPROACH_LABELS[feature.approach_landmark]||feature.approach_landmark.toUpperCase().replaceAll('_',' '))+' APPROACH';
 }
 function draw(){
  if(!data)return;
  ctx.clearRect(0,0,1000,1240);ctx.fillStyle='#111917';ctx.fillRect(0,0,1000,1240);
  ctx.fillStyle='#c3c7aa';ctx.font='17px "Courier New", monospace';ctx.fillText('ROSE / CONTINENTAL PERCEPT',30,28);
  ctx.font='11px "Courier New", monospace';
  ctx.fillText(data.imported?'EXPORTED ROSE-SURVEY / DISPLAY ONLY / NO ROUTE OR SAVED-WORLD CHANGE':'CONFIRMED ANCHORS · INTERPRETED INK FORMS · UNMEASURED EXTENT',30,1222);
  const corners=data.source_image.paper_corners.map(point=>project([point[0]/data.source_image.width,point[1]/data.source_image.height]));
  ctx.beginPath();corners.forEach((point,index)=>index?ctx.lineTo(...point):ctx.moveTo(...point));ctx.closePath();ctx.fillStyle='#282e26';ctx.fill();ctx.strokeStyle='#556250';ctx.stroke();
  for(const feature of data.features){
   if(feature.geometry!=='polygon')continue;
   ctx.beginPath();feature.points.map(project).forEach((point,index)=>index?ctx.lineTo(...point):ctx.moveTo(...point));if(feature.kind!=='channel')ctx.closePath();
   ctx.fillStyle=COLORS[feature.kind]||'#56634e';ctx.strokeStyle=feature.id===selected?'#ecd9aa':'#8ba08777';ctx.lineWidth=feature.id===selected?3:1;
   if(feature.kind!=='channel')ctx.fill();ctx.stroke();
   if(feature.kind==='forest'){
    const points=feature.points.map(project),xs=points.map(point=>point[0]),ys=points.map(point=>point[1]);
    ctx.save();ctx.clip();ctx.strokeStyle='#b8c9a033';ctx.lineWidth=1;
    for(let y=Math.min(...ys);y<Math.max(...ys);y+=14)for(let x=Math.min(...xs);x<Math.max(...xs);x+=18){
     ctx.beginPath();ctx.moveTo(x-4,y+5);ctx.lineTo(x,y-4);ctx.lineTo(x+4,y+5);ctx.moveTo(x,y-3);ctx.lineTo(x,y+8);ctx.stroke();
    }
    ctx.restore();
   }
  }
  for(const feature of data.features){
   if(feature.geometry!=='point')continue;
   const [x,y]=project(feature.points[0]);
   ctx.strokeStyle=COLORS[feature.kind];ctx.lineWidth=feature.id===selected?3:1.5;ctx.beginPath();
   if(feature.kind==='monument'){for(let index=0;index<70;index++){const angle=index*.19,radius=2+index*.18,px=x+Math.cos(angle)*radius,py=y+Math.sin(angle)*radius*.65;index?ctx.lineTo(px,py):ctx.moveTo(px,py);}}
   else{ctx.arc(x,y,8,0,Math.PI*2);ctx.moveTo(x-12,y);ctx.lineTo(x+12,y);ctx.moveTo(x,y-12);ctx.lineTo(x,y+12);}
   ctx.stroke();
   if(feature.kind==='anchor'){
    ctx.fillStyle=COLORS.anchor;ctx.font='13px "Courier New", monospace';const align=x>650?'right':'left';ctx.textAlign=align;
    ctx.fillText(feature.name,x+(align==='right'?-16:16),y-13);ctx.textAlign='left';
   }
  }
 }
 function choose(id){selected=id;get('survey-feature').value=id;describe();draw();}
 function configure(callbacks){
  hooks=callbacks;
  get('survey-feature').onchange=()=>choose(get('survey-feature').value);
  get('survey-approach').onclick=()=>{if(imported)return;const feature=data?.features.find(candidate=>candidate.id===selected);if(feature?.approach_landmark)hooks.selectApproach?.(feature.approach_landmark);};
  const input=get('survey-import');
  input.onchange=async event=>{
   const file=event.target.files?.[0];
   if(!file)return;
   try{
    const next=await importFile(file);
    status(`Loaded ${next.features.length} features from ${file.name}. Display only: no route, destination or saved world changed. Reload restores the supplied survey.`);
   }catch(error){status('Import rejected: '+error.message,true);}
   finally{event.target.value='';}
  };
  canvas.onclick=event=>{
   if(!data)return;
   const rect=canvas.getBoundingClientRect(),point=[(event.clientX-rect.left)*1000/rect.width,(event.clientY-rect.top)*1240/rect.height];
   const matches=data.features.map(feature=>({feature,distance:Math.min(...feature.points.map(corner=>{const [x,y]=project(corner);return Math.hypot(point[0]-x,point[1]-y);}))})).sort((first,second)=>first.distance-second.distance);
   if(matches[0]?.distance<60)choose(matches[0].feature.id);
  };
  const stamp=loadStamp;
  registerPromise=fetch('/survey-approaches.json').then(response=>{if(!response.ok)throw Error('The approach register is unavailable.');return response.json();}).then(list=>{
   if(!Array.isArray(list))throw Error('The approach register is invalid.');
   knownApproaches=new Set(list.filter(item=>item&&typeof item.id==='string').map(item=>item.id));
   return knownApproaches;
  }).catch(()=>null);
  fetch('/continental-survey.json').then(response=>{if(!response.ok)throw Error('Continental survey unavailable.');return response.json();}).then(value=>{if(stamp===loadStamp)load(value);}).catch(error=>{if(stamp===loadStamp)get('survey-description').textContent=error.message;});
 }
 return{configure,load,loadExport,importFile,draw,choose,get data(){return data;}};
})();
