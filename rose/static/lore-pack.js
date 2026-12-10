'use strict';
/* Saves bounded host-stored lore entries. The host enforces every limit. */
(function(){
 const MAX_IMAGE=4*1024*1024;
 const form=document.getElementById('lore-form');
 const title=document.getElementById('lore-title');
 const text=document.getElementById('lore-text');
 const file=document.getElementById('lore-image');
 const saveButton=document.getElementById('lore-save');
 const status=document.getElementById('lore-status');
 const list=document.getElementById('lore-entries');

 function note(message,failed){status.textContent=message;status.dataset.failed=failed?'true':'false';}
 function add(parent,name,value){const node=document.createElement(name);node.textContent=value;parent.appendChild(node);return node;}
 function render(pack){
  list.replaceChildren();
  const entries=pack&&Array.isArray(pack.entries)?pack.entries:[];
  if(!entries.length){add(list,'li','No entries saved yet.');return;}
  for(const entry of entries){
   const item=document.createElement('li');
   add(item,'h2',entry.title);
   if(entry.text)add(item,'p',entry.text);
   if(entry.image){
    const image=document.createElement('img');image.src='/lore-pack/images/'+entry.image.file;image.alt=entry.title;image.loading='lazy';item.appendChild(image);
    add(item,'p','JPEG · '+entry.image.bytes+' bytes · SHA-256 '+entry.image.sha256.slice(0,12)+'…');
   }
   list.appendChild(item);
  }
 }
 async function load(){
  const response=await fetch('/lore-pack.json',{cache:'no-store'});
  if(!response.ok)throw Error('The lore pack could not be loaded.');
  const pack=await response.json();render(pack);return pack;
 }
 function toBase64(bytes){
  let binary='';
  for(let index=0;index<bytes.length;index+=0x8000)binary+=String.fromCharCode.apply(null,bytes.subarray(index,index+0x8000));
  return btoa(binary);
 }
 async function save(event){
  if(event)event.preventDefault();
  try{
   const name=title.value.trim();
   if(!name)throw Error('Enter a title.');
   const chosen=file.files&&file.files[0];
   const body=text.value;
   if(!chosen&&!body.trim())throw Error('Enter text or choose a JPEG.');
   if(chosen&&chosen.size>MAX_IMAGE)throw Error('Choose a JPEG of 4 MiB or less.');
   if(new TextEncoder().encode(body).length>65536)throw Error('Text must be at most 64 KiB.');
   const payload={title:name};
   if(body)payload.text=body;
   if(chosen)payload.data=toBase64(new Uint8Array(await chosen.arrayBuffer()));
   saveButton.disabled=true;note('Saving…',false);
   const response=await fetch('/lore-pack',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
   const result=await response.json().catch(()=>({}));
   if(!response.ok)throw Error(result.error||'The entry was not saved.');
   form.reset();await load();note('Saved “'+name+'” on the host. Clients on this network can read it.',false);return result;
  }catch(error){note(error.message,true);throw error;}
  finally{saveButton.disabled=false;}
 }
 if(form)form.addEventListener('submit',save);
 window.RoseLorePack={load,save,render};
 if(list)load().catch(error=>note(error.message,true));
})();
