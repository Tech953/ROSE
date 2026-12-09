'use strict';
/* A Rose-survey is displayed as source-local geometry. It adds no route,
   selects no destination and changes no saved world. */
window.RoseSurvey=(()=>{
 const get=id=>document.getElementById(id),canvas=get('survey-canvas'),ctx=canvas.getContext('2d'),project=p=>[70+p[0]*860,46+p[1]*1147];
 const FORMAT='Rose-survey',VERSION=1,MAX_BYTES=4*1024*1024,MAX_FEATURES=200,MAX_POLYGON=64;
 const KINDS=['forest','settlement','ridge','water','channel','anchor','monument'];
 const ROOT_KEYS=['format','version','title','source','drawing','coordinates','scale','travel','features'];
 const DRAWING_KEYS=['url','width','height','paper_corners'];
 const SCALE_KEYS=['comparison','planetary_context','percept','boundary','monuments','metric_transform','boundary_note'];
 const FEATURE_KEYS=['id','name','geometry','kind','confidence','description','points','approach_landmark','aliases'];
 const COLORS={forest:'#405946',settlement:'#747566',ridge:'#6e544c',water:'#304d59',channel:'#7d9aaa',anchor:'#ecd9aa',monument:'#c1a99c'};
 const APPROACH_LABELS={foothills:'FOOTHILL',red_gate:'RED OBSERVATION'};
 const CONTROL=/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/,IDENTIFIER=/^[a-z0-9][a-z0-9-]{0,63}$/,LOCAL_PATH=/^\/[A-Za-z0-9._~/-]+$/;
 const isObject=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
 const same=(first,second)=>Math.round(first[0]*1e6)===Math.round(second[0]*1e6)&&Math.round(first[1]*1e6)===Math.round(second[1]*1e6);
 let data=null,selected=null,hooks=null,imported=false,knownApproaches=null,registerPromise=null,loadStamp=0;

 function keys(value,allowed,label){
  const extra=Object.keys(value).filter(key=>!allowed.includes(key));
  if(extra.length)throw Error('Unexpected '+label+' field: '+extra[0]+'.');
 }
 function text(value,label,low,high){
  if(typeof value!=='string')throw Error(label+' must be text.');
  const clean=value.trim();
  if(clean.length<low||clean.length>high)throw Error(`${label} must be ${low}-${high} characters.`);
  if(CONTROL.test(clean))throw Error(label+' contains an unsupported control character.');
  return clean;
 }
 function integer(value,label,low,high){
  if(!Number.isInteger(value)||value<low||value>high)throw Error(`${label} must be an integer from ${low} to ${high}.`);
  return value;
 }
 function number(value,label,high){
  if(typeof value!=='number'||!Number.isFinite(value)||value<0||value>high)throw Error(`${label} must be a number from 0 to ${high}.`);
  return value;
 }
 function pair(value,label,maxX,maxY){
  if(!Array.isArray(value)||value.length!==2)throw Error(label+' must be an [x, y] pair.');
  return [number(value[0],label+' x',maxX),number(value[1],label+' y',maxY)];
 }
 function checkDrawing(raw){
  if(!isObject(raw))throw Error('The survey needs a drawing record.');
  keys(raw,DRAWING_KEYS,'drawing');
  const url=text(raw.url,'Drawing URL',1,200);
  if(!LOCAL_PATH.test(url)||url.includes('//')||url.split('/').includes('..')||url.endsWith('/'))throw Error('Drawing URL must be a local absolute path such as /continental-reference.jpg.');
  const width=integer(raw.width,'Drawing width',1,20000),height=integer(raw.height,'Drawing height',1,20000);
  if(!Array.isArray(raw.paper_corners)||raw.paper_corners.length!==4)throw Error('Paper corners must be four [x, y] pairs in drawing pixels.');
  const corners=raw.paper_corners.map((point,index)=>pair(point,`Paper corner ${index+1}`,width,height));
  let area=0;
  for(let index=0;index<4;index++)area+=corners[index][0]*corners[(index+1)%4][1]-corners[(index+1)%4][0]*corners[index][1];
  if(Math.abs(area)/2<1)throw Error('Paper corners must enclose an area.');
  return {url,width,height,paper_corners:corners};
 }
 function checkScale(raw){
  if(!isObject(raw))throw Error('The survey scale must be an object.');
  keys(raw,SCALE_KEYS,'scale');
  const value={};
  for(const key of ['comparison','planetary_context','percept','boundary','monuments'])if(key in raw)value[key]=text(raw[key],'Scale '+key.replaceAll('_',' '),1,400);
  if('boundary_note' in raw)value.boundary_note=text(raw.boundary_note,'Scale boundary note',0,400);
  if('metric_transform' in raw&&raw.metric_transform!==null)throw Error('Rose-survey has no metric transform; keep metric_transform null or omit it.');
  value.metric_transform=null;
  return value;
 }
 function checkFeature(raw,index,ids,approaches){
  if(!isObject(raw))throw Error(`Feature ${index+1} must be an object.`);
  keys(raw,FEATURE_KEYS,'feature');
  if(typeof raw.id!=='string'||!IDENTIFIER.test(raw.id))throw Error('Feature id must be lowercase letters, digits and single hyphens, starting with a letter or digit.');
  const id=raw.id;
  if(ids.has(id))throw Error('Duplicate feature id: '+id+'.');
  const name=text(raw.name,'Feature name',1,80);
  if(raw.geometry!=='polygon'&&raw.geometry!=='point')throw Error('Feature geometry must be polygon or point.');
  const geometry=raw.geometry;
  if(!KINDS.includes(raw.kind))throw Error('Feature kind must be one of: '+KINDS.join(', ')+'.');
  const kind=raw.kind;
  const confidence=text(raw.confidence,'Feature confidence',1,120);
  const description=text(raw.description,'Feature description',0,400);
  if(!Array.isArray(raw.points))throw Error('Feature points must be a list.');
  const low=geometry==='point'?1:3,high=geometry==='point'?1:MAX_POLYGON;
  if(raw.points.length<low||raw.points.length>high)throw Error(`A ${geometry} feature needs ${low}-${high} points.`);
  const points=raw.points.map((point,number)=>pair(point,`Feature ${id} point ${number+1}`,1,1));
  for(let number=1;number<points.length;number++)if(same(points[number-1],points[number]))throw Error(`Feature ${id} repeats a vertex.`);
  if(geometry==='polygon'&&same(points[0],points[points.length-1]))throw Error(`Feature ${id} repeats its first vertex at the end; polygons close automatically.`);
  const result={id,name,geometry,kind,confidence,description,points};
  if('approach_landmark' in raw){
   if(kind!=='anchor')throw Error('Only an anchor feature may select an approach landmark.');
   const approach=text(raw.approach_landmark,'Approach landmark',1,40);
   if(!approaches)throw Error('The approach register is unavailable; an approach link cannot be checked.');
   if(!approaches.has(approach))throw Error('Unknown approach landmark: '+approach+'.');
   result.approach_landmark=approach;
  }
  if('aliases' in raw){
   if(!Array.isArray(raw.aliases)||raw.aliases.length>8)throw Error('Feature aliases must be a list of at most eight strings.');
   const aliases=raw.aliases.map(alias=>text(alias,'Feature alias',1,80));
   if(new Set(aliases).size!==aliases.length)throw Error(`Feature ${id} repeats an alias.`);
   if(aliases.length)result.aliases=aliases;
  }
  ids.add(id);
  return result;
 }
 function fromExport(raw){
  if(!isObject(raw))throw Error('A Rose survey must be a JSON object.');
  keys(raw,ROOT_KEYS,'survey');
  if(raw.format!==FORMAT||!Number.isInteger(raw.version)||raw.version!==VERSION)throw Error('Use a Rose-survey version 1 document.');
  const title=text(raw.title,'Survey title',1,120);
  const source=text(raw.source,'Survey source',0,300);
  const drawing=checkDrawing(raw.drawing);
  const coordinates=text(raw.coordinates,'Survey coordinates note',1,400);
  const scale=checkScale(raw.scale);
  const travel=text(raw.travel,'Survey travel note',1,400);
  if(!Array.isArray(raw.features)||raw.features.length<1||raw.features.length>MAX_FEATURES)throw Error('A survey needs 1-200 features.');
  const ids=new Set();
  return {imported:true,format:FORMAT,version:VERSION,title,source,source_image:drawing,coordinates,scale,travel,
   features:raw.features.map((feature,index)=>checkFeature(feature,index,ids,knownApproaches))};
 }
 function legacy(value){
  if(value?.schema!==1||!Array.isArray(value.features)||!value.features.length||value.features.length>MAX_FEATURES)throw Error('Invalid continental survey.');
  const ids=new Set();
  for(const feature of value.features){
   if(typeof feature.id!=='string'||!feature.id||ids.has(feature.id)||!['polygon','point'].includes(feature.geometry)||!Array.isArray(feature.points)||!feature.points.length||
    (feature.geometry==='point'&&feature.points.length!==1)||(feature.geometry==='polygon'&&(feature.points.length<3||feature.points.length>MAX_POLYGON))||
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
