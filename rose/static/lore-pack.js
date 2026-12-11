'use strict';
/* Saves bounded host-stored lore entries. The host enforces every limit. */
(function(){
 const MAX_IMAGE=4*1024*1024;
 const form=document.getElementById('lore-form');
 const title=document.getElementById('lore-title');
 const text=document.getElementById('lore-text');
 const file=document.getElementById('lore-image');
 const imageLabel=document.getElementById('lore-image-label');
 const saveButton=document.getElementById('lore-save');
 const cancelButton=document.getElementById('lore-cancel');
 const status=document.getElementById('lore-status');
 const list=document.getElementById('lore-entries');
 const editNote=document.getElementById('lore-edit-note');
 const removeLabel=document.getElementById('lore-remove-image-label');
 const removeImage=document.getElementById('lore-remove-image');
 let editingId=null,editingEntry=null,pendingDelete=null;

 function note(message,failed){status.textContent=message;status.dataset.failed=failed?'true':'false';}
 function add(parent,name,value){const node=document.createElement(name);node.textContent=value;parent.appendChild(node);return node;}
 function button(label){const node=document.createElement('button');node.type='button';node.textContent=label;return node;}
 function clearDeletePrompt(){
  if(!pendingDelete)return;
  pendingDelete.button.textContent='DELETE';pendingDelete.button.setAttribute('aria-label','Delete '+pendingDelete.title);pendingDelete.button.dataset.confirm='false';pendingDelete=null;
 }
 function resetForm(){
  clearDeletePrompt();form.reset();
  editingId=null;editingEntry=null;
  saveButton.textContent='SAVE ENTRY';cancelButton.hidden=true;
  editNote.hidden=true;removeLabel.hidden=true;removeImage.checked=false;
  imageLabel.hidden=false;file.disabled=false;
 }
 function startEdit(entry){
  clearDeletePrompt();
  editingId=entry.id;editingEntry=entry;
  title.value=entry.title;text.value=entry.text;
  file.value='';file.disabled=true;imageLabel.hidden=true;
  removeImage.checked=false;removeLabel.hidden=!entry.image;
  editNote.textContent=entry.image?'Editing changes the title and text. The saved JPEG stays unless you remove it. To replace it, remove this JPEG and add a new entry.':'Editing changes the title and text. Add a new entry if you need a JPEG.';
  editNote.hidden=false;
  saveButton.textContent='SAVE CHANGES';cancelButton.hidden=false;
  note('Editing “'+entry.title+'”.',false);
  if(title.focus)title.focus();
  if(form.scrollIntoView)form.scrollIntoView({block:'start'});
 }
 function cancelEdit(){
  if(!editingId)return;
  resetForm();note('Edit cancelled. The saved entry is unchanged.',false);
  if(title.focus)title.focus();
 }
 function requestDelete(entry,control){
  if(pendingDelete&&pendingDelete.id===entry.id){pendingDelete=null;return remove(entry,control);}
  clearDeletePrompt();
  pendingDelete={id:entry.id,title:entry.title,button:control};
  control.textContent='CONFIRM DELETE';control.setAttribute('aria-label','Confirm delete '+entry.title);control.dataset.confirm='true';
  note('Press CONFIRM DELETE to remove “'+entry.title+'”.',false);
 }
 async function remove(entry,control){
  clearDeletePrompt();
  if(control){control.disabled=true;control.textContent='DELETING…';}
  note('Deleting “'+entry.title+'”…',false);
  try{
   const response=await fetch('/lore-pack/'+encodeURIComponent(entry.id),{method:'DELETE'});
   const result=await response.json().catch(()=>({}));
   if(!response.ok)throw Error(result.error||'The entry was not deleted.');
   if(editingId===entry.id)resetForm();
   await load();note('Deleted “'+entry.title+'” from the host.',false);return result;
  }catch(error){
   if(control){control.disabled=false;control.textContent='DELETE';control.setAttribute('aria-label','Delete '+entry.title);control.dataset.confirm='false';}
   note(error.message,true);throw error;
  }
 }
 function render(pack){
  pendingDelete=null;list.replaceChildren();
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
   const actions=document.createElement('div');actions.className='lore-entry-actions';
   const edit=button('EDIT');edit.setAttribute('aria-label','Edit '+entry.title);edit.addEventListener('click',()=>startEdit(entry));
   const removeButton=button('DELETE');removeButton.setAttribute('aria-label','Delete '+entry.title);removeButton.addEventListener('click',()=>requestDelete(entry,removeButton));
   actions.appendChild(edit);actions.appendChild(removeButton);item.appendChild(actions);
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
   const body=text.value;
   if(editingId){
    const current=editingEntry;
    if(!current)throw Error('Choose an entry to edit.');
    if(file.files&&file.files[0])throw Error('To replace the JPEG, delete this entry and add a new one.');
    const remove=Boolean(removeImage.checked);
    if(!body.trim()&&(!current.image||remove))throw Error(remove?'Enter text before you remove the JPEG.':'Enter text or choose a JPEG.');
    if(new TextEncoder().encode(body).length>65536)throw Error('Text must be at most 64 KiB.');
    const payload={title:name,text:body};if(remove)payload.remove_image=true;
    saveButton.disabled=true;note('Saving changes…',false);
    const response=await fetch('/lore-pack/'+encodeURIComponent(editingId),{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const result=await response.json().catch(()=>({}));
    if(!response.ok)throw Error(result.error||'The entry was not changed.');
    resetForm();await load();note('Updated “'+name+'” on the host. Clients on this network can read it.',false);return result;
   }
   const chosen=file.files&&file.files[0];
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
   resetForm();await load();note('Saved “'+name+'” on the host. Clients on this network can read it.',false);return result;
  }catch(error){note(error.message,true);throw error;}
  finally{saveButton.disabled=false;}
 }
 if(form)form.addEventListener('submit',save);
 if(cancelButton)cancelButton.addEventListener('click',cancelEdit);
 window.RoseLorePack={load,save,render,edit:startEdit,cancel:cancelEdit,remove,requestDelete};
 if(list)load().catch(error=>note(error.message,true));
})();
