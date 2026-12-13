'use strict';
window.RoseCreator={};
(()=>{
 const C=window.RoseCreator,get=id=>document.getElementById(id),make=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n;};
 const fields=['pronouns','origin','form','presentation','affiliation','affinity','mod','bio','goal','boundary','appearance','voice','mannerisms','age'];
 let catalog=null;
 function message(text){get('character-message').textContent=text;}
 function spec(id){return catalog?.perks?.[id];}
 function meetsCharacter(c,id){const v=spec(id);if(!v)return false;const need=v.requirements,base=catalog?.presets?.[c.role]||{};return Number(c.attributes?.[need.attribute]??base.attributes?.[need.attribute]??0)>=3||Number(c.skills?.[need.skill]??base.skills?.[need.skill]??0)>=2;}
 function formMeets(id){const v=spec(id);if(!v)return false;const need=v.requirements;return Number(get('char-attr-'+need.attribute)?.value)>=3||Number(get('char-skill-'+need.skill)?.value)>=2;}
 function reason(id){const v=spec(id);if(!v)return 'Name a registered perk.';const need=v.requirements;return v.label+' requires '+need.attribute.charAt(0).toUpperCase()+need.attribute.slice(1)+' 3 or the '+need.skill+' skill at 2.';}
 function syncPerks(){const p=get('char-perk');if(!p)return;const options=Array.from(p.children);for(const o of options)if(o.value)o.disabled=!formMeets(o.value);const selected=options.find(o=>o.value===p.value);if(selected&&selected.disabled)p.value='';}
 function totals(){syncPerks();const a=Object.keys(catalog.attributes).reduce((s,k)=>s+Number(get('char-attr-'+k).value),0),sk=Object.keys(catalog.skills).reduce((s,k)=>s+Number(get('char-skill-'+k).value),0),perk=get('char-perk')?.value;get('character-budget').textContent=`Attributes ${a}/8 · training ${sk}/6 · starting perk ${perk?'1/1':'0/1'}. Identity and affiliations do not grant clearance.`;}
 C.role=()=>get('build').value;
 C.read=()=>{
  if(!catalog)throw Error('Character catalog is still loading.');
  const c={schema:3,role:C.role(),attributes:{},skills:{},perks:[]};for(const k of fields)c[k]=get('char-'+k).value;
  const perk=get('char-perk');if(perk&&perk.value)c.perks=[perk.value];
  if(!['automatic',...Object.keys(catalog.visual_profiles)].includes(c.presentation))throw Error('Choose a registered rendered presentation.');
  for(const k of Object.keys(catalog.attributes))c.attributes[k]=Number(get('char-attr-'+k).value);
  for(const k of Object.keys(catalog.skills)){const v=Number(get('char-skill-'+k).value);if(v)c.skills[k]=v;}
  if(Object.values(c.attributes).some(v=>!Number.isInteger(v)||v<1||v>4)||Object.values(c.attributes).reduce((a,b)=>a+b,0)!==8)throw Error('Allocate exactly 8 attribute points, with scores 1–4.');
  if(Object.values(c.skills).some(v=>!Number.isInteger(v)||v<0||v>3)||Object.values(c.skills).reduce((a,b)=>a+b,0)>6)throw Error('Allocate at most 6 proficiency points, with scores 0–3.');
  if(c.perks.length&&!meetsCharacter(c,c.perks[0]))throw Error(reason(c.perks[0]));
  return c;
 };
 C.set=(role,c)=>{
  if(!catalog?.roles[role])throw Error('Unknown discipline.');get('build').value=role;
  const defaults=catalog.presets[role];for(const k of fields)get('char-'+k).value=c[k]??defaults[k]??'';
  const perk=get('char-perk');if(perk)perk.value=(c.perks||[])[0]||'';
  for(const k of Object.keys(catalog.attributes))get('char-attr-'+k).value=c.attributes?.[k]??defaults.attributes[k];
  for(const k of Object.keys(catalog.skills))get('char-skill-'+k).value=c.skills?.[k]||0;totals();
 };
 C.init=c=>{
  catalog=c;const prior=get('build').value;get('build').replaceChildren(...Object.keys(c.roles).map(k=>new Option(k,k)));
  const area=get('character-fields');area.replaceChildren();const labels={pronouns:'Pronouns',origin:'Origin',form:'Embodiment concept',affiliation:'Affiliation or aspiration',affinity:'Affinity',mod:'Starting bio-mod blueprint',bio:'Biography and backstory',goal:'Goal',boundary:'Boundaries',appearance:'Appearance',voice:'Voice and dialogue style',mannerisms:'Mannerisms',age:'Age description (optional)'};
  labels.presentation='Rendered field presentation';
  const lists={origin:c.origins,form:c.forms,presentation:['automatic',...Object.keys(c.visual_profiles)],affiliation:c.affiliations,affinity:c.affinities,mod:Object.keys(c.mods)};
  for(const k of fields){const label=make('label',labels[k]),input=make(lists[k]?'select':['bio','goal','boundary','appearance','voice','mannerisms'].includes(k)?'textarea':'input');input.id='char-'+k;if(lists[k])input.append(...lists[k].map(v=>new Option(k==='mod'?c.mods[v].label:k==='presentation'?(v==='automatic'?'Automatic from embodiment and discipline':c.visual_profiles[v].label):v,v)));else{input.maxLength=c.text_limits[k];input.rows=k==='bio'?6:3;}label.append(input);if(k==='presentation')label.append(make('small','Select a field body and costume. Written appearance is retained for dialogue; it does not generate a new mesh.'));area.append(label);}
  const attrs=get('character-attributes');attrs.replaceChildren();for(const [k,desc]of Object.entries(c.attributes)){const label=make('label',k.toUpperCase()),input=make('input');input.id='char-attr-'+k;input.type='number';input.min=1;input.max=4;input.oninput=totals;label.append(input,make('small',desc));attrs.append(label);}
  const skills=get('character-skills');skills.replaceChildren();for(const [k,v]of Object.entries(c.skills)){const label=make('label',v.label),input=make('input');input.id='char-skill-'+k;input.type='number';input.min=0;input.max=3;input.oninput=totals;label.append(input,make('small',v.usage));skills.append(label);}
  const perks=get('character-perks');perks.replaceChildren();const plabel=make('label','Starting perk'),psel=make('select');psel.id='char-perk';psel.append(new Option('No starting perk',''),...Object.entries(c.perks).map(([id,v])=>{const option=new Option(v.label+' ['+v.category+'/'+v.rarity+'] — '+v.effect+' · needs '+v.requirement,id);option.title=v.description;option.disabled=!formMeets(id);return option;}));plabel.append(psel,make('small',c.perk_rule||'One optional starting perk; a second is recorded in play.'));perks.append(plabel);psel.onchange=totals;
  C.set(c.roles[prior]?prior:'Fractech Archivist',c.presets[c.roles[prior]?prior:'Fractech Archivist']);
  get('build').onchange=()=>C.set(C.role(),catalog.presets[C.role()]);C.ready=true;
 };
 function bundle(){return {format:'Rose-character',version:3,role:C.role(),character:C.read()};}
 function applyBundle(b){
  const ids=['build','char-perk',...fields.map(k=>'char-'+k),...Object.keys(catalog.attributes).map(k=>'char-attr-'+k),...Object.keys(catalog.skills).map(k=>'char-skill-'+k)],prior=ids.map(id=>[id,get(id).value]);
  try{if(!b||!b.character||typeof b.character!=='object'||Array.isArray(b.character))throw Error('The template needs a character record.');if(b.character.perks!==undefined&&(!Array.isArray(b.character.perks)||b.character.perks.length>1))throw Error('A character template can carry at most one starting perk.');const perk=b.character.perks?.[0],base=catalog.presets[b.role],probe={role:b.role,...b.character,attributes:{...(base?.attributes||{}),...(b.character.attributes||{})},skills:{...(base?.skills||{}),...(b.character.skills||{})}};if(perk&&base&&!meetsCharacter(probe,perk))throw Error(reason(perk));C.set(b.role,b.character);C.read();}catch(e){for(const[id,value]of prior)get(id).value=value;totals();throw Error(e.message+' Your previous draft is retained.');}
 }
 C.bundle=bundle;C.applyBundle=applyBundle;
 get('character-draft').onclick=()=>{try{if(!RoseUI.write('localStorage','rose-character-draft',JSON.stringify(bundle())))throw Error('Browser storage is unavailable. Export the template to keep your draft.');message('Character draft saved in this browser.');}catch(e){message(e.message);}};
 get('character-load').onclick=()=>{try{const raw=RoseUI.read('localStorage','rose-character-draft');if(!raw)throw Error('No saved character draft is available.');applyBundle(JSON.parse(raw));message('Draft loaded.');}catch(e){message(e.message);}};
 get('character-export').onclick=()=>{try{const blob=new Blob([JSON.stringify(bundle(),null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=make('a');a.href=url;a.download='Rose-character.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);message('Exported the character template; earned progress stays in the world save.');}catch(e){message(e.message);}};
 get('character-import').onchange=async e=>{try{const file=e.target.files[0];if(!file)return;if(file.size>65536)throw Error('Character template must be at most 64 KiB.');const b=JSON.parse(await file.text());if(!((['Rose-character','Stem-character'].includes(b.format)&&[2,3].includes(b.version))||(b.format==='THORNS-character'&&b.version===1)))throw Error('Use a Rose v2/v3, Stem v2/v3 or THORNS v1 character template.');applyBundle(b);message('Template loaded; the server validates it when you enter or apply.');}catch(e){message(e.message);}finally{e.target.value='';}};
})();
