'use strict';
/* Rose-survey v1 validation shared by the game panel and the trace page.
   This module checks a document only: it adds no route, unlocks no destination
   and changes no saved world. rose/survey.py stays the authoritative validator. */
window.RoseSurveyFormat=(()=>{
 const FORMAT='Rose-survey',VERSION=1,MAX_FEATURES=200,MAX_POLYGON=64;
 const KINDS=['forest','settlement','ridge','water','channel','anchor','monument'];
 const ROOT_KEYS=['format','version','title','source','drawing','coordinates','scale','travel','features'];
 const DRAWING_KEYS=['url','width','height','paper_corners'];
 const SCALE_KEYS=['comparison','planetary_context','percept','boundary','monuments','metric_transform','boundary_note'];
 const FEATURE_KEYS=['id','name','geometry','kind','confidence','description','points','approach_landmark','aliases'];
 const CONTROL=/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/;
 const IDENTIFIER=/^[a-z0-9][a-z0-9-]{0,63}$/;
 const LOCAL_PATH=/^\/[A-Za-z0-9._~/-]+$/;
 const isObject=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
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
 function checkFeature(raw,index,ids,approaches,requireRegister){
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
   if(!approaches&&requireRegister)throw Error('The approach register is unavailable; an approach link cannot be checked.');
   if(approaches&&!approaches.has(approach))throw Error('Unknown approach landmark: '+approach+'.');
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
 function check(raw,approaches,options={}){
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
  const knownApproaches=approaches?new Set(approaches):null;
  const requireRegister=!!options.requireRegister;
  return {format:FORMAT,version:VERSION,title,source,drawing,coordinates,scale,travel,
   features:raw.features.map((feature,index)=>checkFeature(feature,index,ids,knownApproaches,requireRegister))};
 }
 return {FORMAT,VERSION,MAX_FEATURES,MAX_POLYGON,KINDS,check};
})();
