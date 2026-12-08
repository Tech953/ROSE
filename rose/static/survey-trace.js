'use strict';
/* Rose-survey v1: local drawing trace, validation and JSON export.
   A trace never adds a route, unlocks a destination or changes a world save. */
window.RoseSurveyTrace=(()=>{
 const FORMAT='Rose-survey',VERSION=1,MAX_FEATURES=200,MAX_POLYGON=64,IMPORT_BYTES=1024*1024;
 const KINDS=['forest','settlement','ridge','water','channel','anchor','monument'];
 const ROOT_KEYS=['format','version','title','source','drawing','coordinates','scale','travel','features'];
 const DRAWING_KEYS=['url','width','height','paper_corners'];
 const SCALE_KEYS=['comparison','planetary_context','percept','boundary','monuments','metric_transform','boundary_note'];
 const FEATURE_KEYS=['id','name','geometry','kind','confidence','description','points','approach_landmark','aliases'];
 const COLORS={forest:'#405946',settlement:'#747566',ridge:'#6e544c',water:'#304d59',channel:'#7d9aaa',anchor:'#ecd9aa',monument:'#c1a99c'};
 const CONTROL=/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/;
 const IDENTIFIER=/^[a-z0-9][a-z0-9-]{0,63}$/;
 const LOCAL_PATH=/^\/[A-Za-z0-9._~/-]+$/;
 const isObject=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
 const get=id=>document.getElementById(id);
 const same=(first,second)=>Math.round(first[0]*1e6)===Math.round(second[0]*1e6)&&Math.round(first[1]*1e6)===Math.round(second[1]*1e6);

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
 function keys(value,allowed,label){
  const extra=Object.keys(value).filter(key=>!allowed.includes(key));
  if(extra.length)throw Error('Unexpected '+label+' field: '+extra[0]+'.');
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
   if(approaches&&!approaches.includes(approach))throw Error('Unknown approach landmark: '+approach+'.');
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
 function check(raw,approaches){
  if(!isObject(raw))throw Error('A Rose survey must be a JSON object.');
  keys(raw,ROOT_KEYS,'survey');
  if(raw.format!==FORMAT||raw.version!==VERSION||!Number.isInteger(raw.version))throw Error('Use a Rose-survey version 1 document.');
  const title=text(raw.title,'Survey title',1,120);
  const source=text(raw.source,'Survey source',0,300);
  const drawing=checkDrawing(raw.drawing);
  const coordinates=text(raw.coordinates,'Survey coordinates note',1,400);
  const scale=checkScale(raw.scale);
  const travel=text(raw.travel,'Survey travel note',1,400);
  if(!Array.isArray(raw.features)||raw.features.length<1||raw.features.length>MAX_FEATURES)throw Error('A survey needs 1-200 features.');
  const ids=new Set();
  return {format:FORMAT,version:VERSION,title,source,drawing,coordinates,scale,travel,
   features:raw.features.map((feature,index)=>checkFeature(feature,index,ids,approaches))};
 }
 function fromLegacy(raw,approaches){
  if(!isObject(raw)||raw.schema!==1||!Array.isArray(raw.features))throw Error('Use a schema 1 continental survey with a feature list.');
  if(!isObject(raw.source_image))throw Error('The continental survey has no source image record.');
  return check({format:FORMAT,version:VERSION,title:raw.title,source:raw.source,
   drawing:{url:raw.source_image.url,width:raw.source_image.width,height:raw.source_image.height,paper_corners:raw.source_image.paper_corners},
   coordinates:raw.coordinates,scale:raw.scale,travel:raw.travel,features:raw.features},approaches);
 }
 function slug(value,index){
  const base=String(value||'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,48);
  return base||'trace-'+index;
 }
 function pointFrom(rect,clientX,clientY){
  if(!rect||!rect.width||!rect.height)return null;
  const x=Math.min(1,Math.max(0,(clientX-rect.left)/rect.width)),y=Math.min(1,Math.max(0,(clientY-rect.top)/rect.height));
  return [Math.round(x*1e5)/1e5,Math.round(y*1e5)/1e5];
 }
 function pixelFrom(rect,clientX,clientY,drawing){
  const point=pointFrom(rect,clientX,clientY);
  return point?[Math.round(point[0]*drawing.width),Math.round(point[1]*drawing.height)]:null;
 }

 let doc=null,approaches=[],approachIds=[],sourceLegacy=null,selectedId=null,mode='select',pending=[],cornerDraft=[],image=null,imageReady=false;
 const selected=()=>doc?.features.find(feature=>feature.id===selectedId)||null;
 const message=(value,error)=>{const node=get('trace-status');node.textContent=value;node.dataset.error=String(!!error);};
 const MODE_NOTES={select:'Select a feature by clicking one of its vertices.',polygon:'Click three or more vertices, then CLOSE POLYGON.',point:'Click one point to add it.',corners:'Click the four paper corners in order; they outline the printed page.'};
 function options(select,values,current){
  const prior=current===undefined?select.value:current;
  select.replaceChildren(...values.map(([label,value])=>{const node=document.createElement('option');node.textContent=label;node.value=value;return node;}));
  if(values.some(([,value])=>value===prior))select.value=prior;
 }
 function applyMode(){
  for(const [id,name] of [['trace-select','select'],['trace-polygon','polygon'],['trace-point','point'],['trace-corners','corners']])get(id).setAttribute('aria-pressed',String(name===mode));
  get('trace-mode-note').textContent=MODE_NOTES[mode];
 }
 function updateTools(){
  get('trace-count').textContent=doc?`${doc.features.length} FEATURES`:'NO SURVEY';
  get('trace-close').disabled=!(mode==='polygon'&&pending.length>=3);
  get('trace-undo').disabled=pending.length===0&&cornerDraft.length===0;
  get('trace-cancel').disabled=pending.length===0&&cornerDraft.length===0&&mode==='select';
  get('trace-delete').disabled=!selected();
 }
 function syncFeatureOptions(){
  if(!doc)return;
  options(get('trace-feature'),doc.features.map(feature=>[feature.name+' / '+feature.kind.toUpperCase(),feature.id]),selectedId);
 }
 function syncDocumentForm(){
  if(!doc)return;
  get('trace-title').value=doc.title;get('trace-source').value=doc.source;get('trace-url').value=doc.drawing.url;
  get('trace-width').value=doc.drawing.width;get('trace-height').value=doc.drawing.height;
 }
 function syncFeatureForm(){
  syncFeatureOptions();
  const feature=selected();
  if(!feature){
   for(const id of ['trace-name','trace-confidence','trace-description','trace-aliases','trace-approach'])get(id).value='';
   get('trace-approach-row').hidden=true;get('trace-delete').disabled=true;
   get('trace-feature-note').textContent='No feature is selected. Add a polygon or point to begin.';
   updateTools();return;
  }
  get('trace-name').value=feature.name;get('trace-kind').value=feature.kind;get('trace-confidence').value=feature.confidence;
  get('trace-description').value=feature.description;get('trace-aliases').value=(feature.aliases||[]).join(', ');
  get('trace-approach').value=feature.approach_landmark||'';get('trace-approach-row').hidden=feature.kind!=='anchor';
  get('trace-delete').disabled=false;
  get('trace-feature-note').textContent=`${feature.geometry.toUpperCase()} / ${feature.points.length} POINT${feature.points.length===1?'':'S'} / ID ${feature.id}`;
  updateTools();
 }
 function resizeSurface(){
  if(!doc||!(doc.drawing.width>0)||!(doc.drawing.height>0))return;
  const scale=Math.min(800/doc.drawing.width,1200/doc.drawing.height),canvas=get('trace-canvas');
  canvas.width=Math.max(1,Math.round(doc.drawing.width*scale));
  canvas.height=Math.max(1,Math.round(doc.drawing.height*scale));
 }
 function draw(){
  if(!doc)return;
  const canvas=get('trace-canvas'),ctx=canvas.getContext('2d'),width=canvas.width,height=canvas.height;
  ctx.clearRect(0,0,width,height);ctx.fillStyle='#111917';ctx.fillRect(0,0,width,height);
  if(imageReady){
   ctx.drawImage(image,0,0,width,height);
  }else{
   ctx.strokeStyle='#31453a';ctx.lineWidth=1;
   for(let x=0;x<width;x+=40){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,height);ctx.stroke();}
   for(let y=0;y<height;y+=40){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(width,y);ctx.stroke();}
   ctx.fillStyle='#a8b4a4';ctx.font='14px "Courier New", monospace';ctx.fillText('DRAWING NOT LOADED / GEOMETRY REMAINS EDITABLE',18,28);
  }
  const project=point=>[point[0]*width,point[1]*height];
  const corners=doc.drawing.paper_corners.map(point=>[point[0]/doc.drawing.width*width,point[1]/doc.drawing.height*height]);
  ctx.save();ctx.setLineDash([7,5]);ctx.beginPath();corners.forEach((point,index)=>index?ctx.lineTo(...point):ctx.moveTo(...point));ctx.closePath();ctx.fillStyle='#ecd9aa14';ctx.fill();ctx.strokeStyle='#d5bf83aa';ctx.lineWidth=1.5;ctx.stroke();ctx.restore();
  for(const feature of doc.features){
   if(feature.geometry!=='polygon')continue;
   ctx.beginPath();feature.points.map(project).forEach((point,index)=>index?ctx.lineTo(...point):ctx.moveTo(...point));ctx.closePath();
   ctx.globalAlpha=.28;ctx.fillStyle=COLORS[feature.kind]||'#56634e';ctx.fill();ctx.globalAlpha=1;
   ctx.strokeStyle=feature.id===selectedId?'#ecd9aa':'#8ba087aa';ctx.lineWidth=feature.id===selectedId?3:1.2;ctx.stroke();
  }
  for(const feature of doc.features){
   if(feature.geometry!=='point')continue;
   const [x,y]=project(feature.points[0]);
   ctx.strokeStyle=feature.id===selectedId?'#ecd9aa':(COLORS[feature.kind]||'#c1a99c');ctx.lineWidth=feature.id===selectedId?3:1.5;
   ctx.beginPath();
   if(feature.kind==='anchor'){ctx.moveTo(x-10,y);ctx.lineTo(x+10,y);ctx.moveTo(x,y-10);ctx.lineTo(x,y+10);}
   else if(feature.kind==='monument'){ctx.arc(x,y,7,0,Math.PI*2);ctx.moveTo(x+2,y);ctx.arc(x,y,2,0,Math.PI*2);}
   else ctx.arc(x,y,5,0,Math.PI*2);
   ctx.stroke();
   if(feature.kind==='anchor'){
    ctx.fillStyle='#ecd9aa';ctx.font='12px "Courier New", monospace';const align=x>width-190?'right':'left';ctx.textAlign=align;
    ctx.fillText(feature.name,x+(align==='right'?-14:14),y-12);ctx.textAlign='left';
   }
  }
  if(pending.length){
   ctx.strokeStyle='#d5bf83';ctx.lineWidth=2;ctx.setLineDash([5,4]);ctx.beginPath();pending.map(project).forEach((point,index)=>index?ctx.lineTo(...point):ctx.moveTo(...point));
   if(pending.length>=3)ctx.lineTo(...project(pending[0]));ctx.stroke();ctx.setLineDash([]);
   for(const point of pending){const [x,y]=project(point);ctx.beginPath();ctx.arc(x,y,3.5,0,Math.PI*2);ctx.fillStyle='#d5bf83';ctx.fill();}
  }
  for(const [index,point] of cornerDraft.entries()){
   const [x,y]=project([point[0]/doc.drawing.width,point[1]/doc.drawing.height]);
   ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);ctx.fillStyle='#d5bf83';ctx.fill();
   ctx.fillStyle='#111917';ctx.font='9px "Courier New", monospace';ctx.fillText(String(index+1),x-2.5,y+3);
  }
  updateTools();
 }
 function selectAt(event,rect){
  const canvas=get('trace-canvas'),x=(event.clientX-rect.left)*canvas.width/rect.width,y=(event.clientY-rect.top)*canvas.height/rect.height;
  let best=null;
  for(const feature of doc.features)for(const point of feature.points){
   const distance=Math.hypot(x-point[0]*canvas.width,y-point[1]*canvas.height);
   if(!best||distance<best.distance)best={id:feature.id,distance};
  }
  if(best&&best.distance<=16){selectedId=best.id;syncFeatureForm();draw();}
  else message('No feature vertex is close to that point. Select from the feature list or add a trace.',true);
 }
 function addFeature(geometry,points){
  const count=doc.features.length+1;let id='trace-'+count,suffix=2;
  while(doc.features.some(feature=>feature.id===id))id='trace-'+count+'-'+suffix++;
  doc.features.push({id,name:'Untitled '+geometry+' '+count,geometry,kind:get('trace-kind').value||'forest',confidence:'inferred drawing interpretation',description:'',points});
  selectedId=id;mode='select';pending=[];cornerDraft=[];applyMode();syncFeatureForm();draw();
  message('Trace added. Name it and state its confidence before export.',false);
 }
 function closePolygon(){
  const points=pending.slice();
  if(points.length>3&&same(points[0],points[points.length-1]))points.pop();
  if(points.length<3){message('A polygon needs at least three vertices.',true);return;}
  addFeature('polygon',points);
 }
 function undoVertex(){
  if(pending.length)pending.pop();else if(cornerDraft.length)cornerDraft.pop();else{message('No pending vertex to undo.',true);return;}
  draw();
 }
 function cancelTrace(){
  pending=[];cornerDraft=[];mode='select';applyMode();draw();
 }
 function removeFeature(){
  const feature=selected();if(!feature)return;
  doc.features=doc.features.filter(candidate=>candidate.id!==feature.id);
  selectedId=doc.features[0]?.id||null;syncFeatureForm();draw();
  message('Removed '+feature.name+'. Export to keep the edited survey.',false);
 }
 function updateSelected(patch){
  const feature=selected();if(!feature)return;
  Object.assign(feature,patch);
  if('kind' in patch){
   if(feature.kind!=='anchor'){delete feature.approach_landmark;get('trace-approach').value='';}
   get('trace-approach-row').hidden=feature.kind!=='anchor';
  }
  syncFeatureOptions();draw();
 }
 function loadDrawing(){
  if(!doc)return;
  imageReady=false;image=new Image();
  image.onload=()=>{imageReady=true;draw();};
  image.onerror=()=>{imageReady=false;draw();message('The drawing at '+doc.drawing.url+' could not be loaded. Geometry remains editable; check the local URL.',true);};
  image.src=doc.drawing.url;
 }
 function download(output){
  const blob=new Blob([JSON.stringify(output,null,2)+'\n'],{type:'application/json'}),objectUrl=window.URL.createObjectURL(blob),link=window.document.createElement('a');
  link.href=objectUrl;link.download='Rose-survey.json';link.click();
  setTimeout(()=>window.URL.revokeObjectURL(objectUrl),1000);
 }
 function exportDocument(){
  if(!doc){message('The survey is still loading.',true);return;}
  if(pending.length||cornerDraft.length){message('Finish or cancel the pending trace before export; it is not in the survey yet.',true);return;}
  try{
   const output=check(doc,approachIds);
   download(output);
   message(`Validated and exported ${output.features.length} features. No route, destination or world save was changed.`,false);
  }catch(error){message(error.message,true);}
 }
 function resetDocument(){
  if(!sourceLegacy){message('The supplied survey is not available.',true);return;}
  try{
   doc=fromLegacy(sourceLegacy,approachIds);selectedId=doc.features[0]?.id||null;
   pending=[];cornerDraft=[];mode='select';applyMode();
   syncDocumentForm();syncFeatureForm();resizeSurface();loadDrawing();draw();
   message('Reloaded the supplied survey. Unimported edits were discarded.',false);
  }catch(error){message(error.message,true);}
 }
 async function importDocument(event){
  const file=event.target.files?.[0];
  if(!file)return;
  try{
   if(file.size>IMPORT_BYTES)throw Error('Imported surveys are limited to 1 MiB.');
   const next=check(JSON.parse(await file.text()),approachIds);
   doc=next;selectedId=doc.features[0]?.id||null;pending=[];cornerDraft=[];mode='select';applyMode();
   syncDocumentForm();syncFeatureForm();resizeSurface();loadDrawing();draw();
   message(`Imported ${doc.features.length} validated features. Nothing is saved on the host.`,false);
  }catch(error){message('Import rejected: '+error.message,true);}
  finally{event.target.value='';}
 }
 function bind(){
  for(const [id,name] of [['trace-select','select'],['trace-polygon','polygon'],['trace-point','point'],['trace-corners','corners']])get(id).onclick=()=>{mode=name;pending=[];cornerDraft=[];applyMode();draw();};
  get('trace-close').onclick=closePolygon;get('trace-undo').onclick=undoVertex;get('trace-cancel').onclick=cancelTrace;get('trace-delete').onclick=removeFeature;
  get('trace-export').onclick=exportDocument;get('trace-reset').onclick=resetDocument;get('trace-import').onchange=importDocument;
  get('trace-feature').onchange=()=>{selectedId=get('trace-feature').value;syncFeatureForm();draw();};
  get('trace-name').oninput=()=>updateSelected({name:get('trace-name').value});
  get('trace-kind').onchange=()=>updateSelected({kind:get('trace-kind').value});
  get('trace-confidence').oninput=()=>updateSelected({confidence:get('trace-confidence').value});
  get('trace-description').oninput=()=>updateSelected({description:get('trace-description').value});
  get('trace-aliases').oninput=()=>{const feature=selected(),aliases=get('trace-aliases').value.split(',').map(alias=>alias.trim()).filter(Boolean);if(!feature)return;if(aliases.length)feature.aliases=aliases;else delete feature.aliases;};
  get('trace-approach').onchange=()=>{const feature=selected();if(!feature)return;const value=get('trace-approach').value;if(value)feature.approach_landmark=value;else delete feature.approach_landmark;draw();};
  get('trace-title').oninput=()=>{if(doc)doc.title=get('trace-title').value;};
  get('trace-source').oninput=()=>{if(doc)doc.source=get('trace-source').value;};
  get('trace-url').onchange=()=>{if(!doc)return;doc.drawing.url=get('trace-url').value.trim();loadDrawing();};
  get('trace-width').onchange=()=>{if(!doc)return;doc.drawing.width=Number(get('trace-width').value);resizeSurface();draw();};
  get('trace-height').onchange=()=>{if(!doc)return;doc.drawing.height=Number(get('trace-height').value);resizeSurface();draw();};
  const canvas=get('trace-canvas');
  canvas.onmousemove=event=>{if(!doc)return;const point=pointFrom(canvas.getBoundingClientRect(),event.clientX,event.clientY);get('trace-pointer').textContent=point?`X ${point[0].toFixed(5)} / Y ${point[1].toFixed(5)}`:'MOVE / NO POINT';};
  canvas.onmouseleave=()=>{get('trace-pointer').textContent='MOVE / NO POINT';};
  canvas.onclick=event=>{
   if(!doc)return;
   const rect=canvas.getBoundingClientRect();
   if(mode==='select'){selectAt(event,rect);return;}
   const point=pointFrom(rect,event.clientX,event.clientY);if(!point)return;
   if(mode==='polygon'){
    if(!pending.length||!same(pending[pending.length-1],point))pending.push(point);
    draw();
   }else if(mode==='point'){
    addFeature('point',[point]);
   }else if(mode==='corners'){
    cornerDraft.push([Math.round(point[0]*doc.drawing.width),Math.round(point[1]*doc.drawing.height)]);
    if(cornerDraft.length===4){
     doc.drawing.paper_corners=cornerDraft.slice();cornerDraft=[];mode='select';applyMode();
     message('Paper corners updated. They outline the printed page; they do not transform the drawing.',false);
    }
    draw();
   }
  };
 }
 async function init(){
  try{
   const [register,legacy]=await Promise.all([
    fetch('/survey-approaches.json').then(response=>{if(!response.ok)throw Error('The approach register is unavailable.');return response.json();}),
    fetch('/continental-survey.json').then(response=>{if(!response.ok)throw Error('The supplied continental survey is unavailable.');return response.json();})
   ]);
   if(!Array.isArray(register)||!register.every(item=>item&&typeof item.id==='string'&&typeof item.name==='string'))throw Error('The approach register is invalid.');
   approaches=register.map(item=>[item.name,item.id]);approachIds=register.map(item=>item.id);sourceLegacy=legacy;
   doc=fromLegacy(legacy,approachIds);selectedId=doc.features[0]?.id||null;
   options(get('trace-approach'),[['No established approach',''],...approaches]);
   options(get('trace-kind'),KINDS.map(kind=>[kind.toUpperCase(),kind]),'forest');
   bind();syncDocumentForm();syncFeatureForm();resizeSurface();loadDrawing();applyMode();draw();
   message(`Loaded the supplied survey: ${doc.features.length} features. Edits stay in this page until you export them.`,false);
  }catch(error){get('trace-error').textContent=error.message;}
 }
 if(typeof window.addEventListener==='function')window.addEventListener('DOMContentLoaded',init);
 return {check,fromLegacy,slug,pointFrom,pixelFrom,init,get data(){return doc;}};
})();
