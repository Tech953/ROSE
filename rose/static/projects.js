'use strict';
/* Rose-project v1 creation templates: the new-world menu, draft, export and bounded import. */
window.RoseProjects={};
(()=>{
 const P=window.RoseProjects,get=id=>document.getElementById(id),make=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n;};
 const KEYS=['format','version','name','description','seed','profile','rules','character'];
 const TEXT={name:80,description:400,seed:80},MAX_BYTES=65536,EDIT=['project-name','seed','engine-profile'];
 let engine=null,templates=null,ready=false;
 const message=text=>{get('project-message').textContent=text;};
 const selected=()=>templates.find(t=>t.id===get('project-template').value)||null;
 function checkRules(rules){
  if(!rules||typeof rules!=='object'||Array.isArray(rules))throw Error('The project needs a validated rules record.');
  for(const[group,fields]of Object.entries(engine.limits)){
   const supplied=rules[group];if(supplied===undefined)continue;
   if(!supplied||typeof supplied!=='object'||Array.isArray(supplied))throw Error(group+' rules must be an object.');
   for(const[key,value]of Object.entries(supplied)){const bounds=fields[key];if(!bounds)throw Error('Unknown project variable '+group+'.'+key+'.');if(!Number.isInteger(value)||value<bounds[0]||value>bounds[1])throw Error(`${group}.${key} must be an integer from ${bounds[0]} to ${bounds[1]}.`);}
  }
 }
 function check(document){
  if(!document||typeof document!=='object'||Array.isArray(document))throw Error('Use a Rose project template document.');
  const extra=Object.keys(document).filter(k=>!KEYS.includes(k));if(extra.length)throw Error('Unsupported project field: '+extra[0]+'.');
  if(document.format!=='Rose-project'||document.version!==1)throw Error('Use a Rose-project version 1 template.');
  for(const[key,limit]of Object.entries(TEXT)){const text=document[key];if(typeof text!=='string'||text.length>limit||/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(text))throw Error('Invalid or oversized project '+key+'.');}
  if(!document.name.trim())throw Error('The project needs a name.');
  if(!engine.profiles.includes(document.profile))throw Error('Choose a listed generation profile.');
  checkRules(document.rules);
  if(document.character!==undefined&&(!document.character||typeof document.character!=='object'||Array.isArray(document.character)))throw Error('The project character record must be an object.');
  return document;
 }
 function snapshot(){const entries=EDIT.map(id=>[id,get(id).value]);for(const input of get('engine-fields').querySelectorAll('input'))entries.push([input.id,input.value]);return entries;}
 function restore(entries){for(const[id,value]of entries){const node=get(id);if(node)node.value=value;}}
 function apply(document,source){
  const doc=check(document),prior=snapshot();
  try{
   RoseField.applyNewWorld(doc.profile,doc.rules);
   get('project-name').value=doc.name;get('seed').value=doc.seed;
   if(doc.character)RoseCreator.applyBundle({format:'Rose-character',version:2,role:doc.character.role,character:doc.character});
  }catch(e){restore(prior);throw e;}
  message(`Applied “${doc.name}”${source?' from the '+source:''}. Review the seed, profile and variables before entering; earned progress and world saves stay in their own records.`);
 }
 function bundle(){
  if(!ready)throw Error('Project templates are still loading.');
  const world=RoseField.newWorld(),starter=selected();
  return {format:'Rose-project',version:1,name:get('project-name').value.trim()||'Untitled Rose project',
   description:starter?starter.description:'',seed:get('seed').value,profile:world.profile,rules:world.rules,character:RoseCreator.read()};
 }
 function note(){const starter=selected();get('project-note').textContent=starter?starter.description:'Choose a listed starter project, or export the current field settings as your own template.';}
 function init(catalog){
  engine=catalog;templates=catalog.projects;
  get('project-template').replaceChildren(...templates.map(t=>new Option(t.label,t.id)));get('project-template').value=templates[0]?.id||'';
  get('project-template').onchange=note;
  get('project-name').value='Untitled Rose project';get('project-name').onkeydown=e=>{if(e.key==='Enter')e.preventDefault();};
  get('project-apply').onclick=()=>{try{const starter=selected();if(!starter)throw Error('Choose a listed starter project.');apply(starter.project,'starter menu');}catch(e){message(e.message);}};
  get('project-save').onclick=()=>{try{if(!RoseUI.write('localStorage','rose-project-draft',JSON.stringify(bundle())))throw Error('Browser storage is unavailable. Export the template to keep it.');message('Project draft saved in this browser.');}catch(e){message(e.message);}};
  get('project-load').onclick=()=>{try{const raw=RoseUI.read('localStorage','rose-project-draft');if(!raw)throw Error('No saved project draft is available.');apply(JSON.parse(raw),'saved draft');}catch(e){message(e.message);}};
  get('project-export').onclick=()=>{try{const blob=new Blob([JSON.stringify(bundle(),null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=make('a');a.href=url;a.download='Rose-project.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);message('Exported the project template; earned progress and world saves stay in their own records.');}catch(e){message(e.message);}};
  get('project-import').onchange=async e=>{try{const file=e.target.files[0];if(!file)return;if(file.size>MAX_BYTES)throw Error('Project template must be at most 64 KiB.');apply(JSON.parse(await file.text()),'imported file');}catch(e){message(e.message);}finally{e.target.value='';}};
  ready=true;note();
 }
 P.init=init;P.bundle=bundle;P.check=check;P.apply=document=>apply(document,'supplied template');
 Object.defineProperty(P,'ready',{get:()=>ready,enumerable:true});
})();
