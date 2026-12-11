'use strict';
/* The lore-pack page saves, edits and deletes entries and shows host refusals. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..'),read=name=>fs.readFileSync(path.join(root,'static',name),'utf8');
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const JPEG=Buffer.from([0xff,0xd8,0xff,0xe0,0,16,0x4a,0x46,0x49,0x46,0,1,0xff,0xd9]);

function surface(){
 let pack={format:'Rose-lore-pack',version:1,entries:[]},posted=null,patched=null,deleted=null,refuse=null,reads=0,sequence=0;
 const ids={};
 const node=(id,tag=id)=>({id,tagName:String(tag).toUpperCase(),textContent:'',value:'',disabled:false,hidden:false,checked:false,files:[],dataset:{},children:[],listeners:{},className:'',type:'',
  addEventListener(type,fn){this.listeners[type]=fn;},
  setAttribute(name,value){this[name]=value;},
  getAttribute(name){return this[name]??null;},
  appendChild(child){this.children.push(child);return child;},
  replaceChildren(){this.children=[];this.textContent='';},
  reset(){ids['lore-title'].value='';ids['lore-text'].value='';ids['lore-image'].files=[];ids['lore-remove-image'].checked=false;},
  focus(){},scrollIntoView(){}});
 for(const id of ['lore-form','lore-title','lore-text','lore-image','lore-image-label','lore-save','lore-cancel','lore-status','lore-entries','lore-edit-note','lore-remove-image-label','lore-remove-image'])ids[id]=node(id);
 ids['lore-cancel'].hidden=true;ids['lore-edit-note'].hidden=true;ids['lore-remove-image-label'].hidden=true;
 const document={getElementById:id=>ids[id]||null,createElement:name=>node(name,name)};
 const refusal=()=>({ok:false,status:403,json:async()=>({error:refuse})});
 const fetch=async(url,options={})=>{
  const method=options.method||'GET';
  if(url==='/lore-pack.json'&&method==='GET'){reads++;return {ok:true,json:async()=>({...pack,entries:pack.entries.map(entry=>({...entry}))})};}
  if(url==='/lore-pack'&&method==='POST'){
   posted=JSON.parse(options.body);
   if(refuse)return refusal();
   const ident=(0xabcd1200+sequence++).toString(16).padStart(8,'0');
   const entry={id:ident,title:posted.title,text:posted.text||'',image:posted.data?{file:'img-'+ident+'.jpg',bytes:JPEG.length,sha256:'a'.repeat(64)}:null};
   pack.entries.push(entry);
   return {ok:true,status:201,json:async()=>({entry})};
  }
  const match=url.match(/^\/lore-pack\/([0-9a-f]{8})$/);
  if(match&&method==='PATCH'){
   patched={url,payload:JSON.parse(options.body)};
   if(refuse)return refusal();
   const entry=pack.entries.find(item=>item.id===match[1]);
   if(!entry)return {ok:false,status:404,json:async()=>({error:'Lore entry not found.'})};
   entry.title=patched.payload.title;entry.text=patched.payload.text;
   if(patched.payload.remove_image)entry.image=null;
   return {ok:true,status:200,json:async()=>({entry:{...entry}})};
  }
  if(match&&method==='DELETE'){
   deleted=url;
   if(refuse)return refusal();
   const index=pack.entries.findIndex(item=>item.id===match[1]);
   if(index<0)return {ok:false,status:404,json:async()=>({error:'Lore entry not found.'})};
   const entry=pack.entries.splice(index,1)[0];
   return {ok:true,status:200,json:async()=>({entry})};
  }
  throw Error('Unexpected request '+method+' '+url);
 };
 const context={console,document,fetch,TextEncoder,btoa:value=>Buffer.from(value,'latin1').toString('base64')};
 context.window=context;
 vm.createContext(context);
 vm.runInContext(read('lore-pack.js'),context,{filename:'lore-pack.js'});
 const entries=()=>pack.entries.map(entry=>({...entry}));
 return {ids,context,page:context.window.RoseLorePack,getPosted:()=>posted,getPatched:()=>patched,getDeleted:()=>deleted,setRefuse:value=>{refuse=value;},reads:()=>reads,entries};
}
const file=(bytes,{name='gate.jpg'}={})=>({name,size:bytes.length,arrayBuffer:async()=>Uint8Array.from(bytes).buffer});
const actions=entry=>entry.children.find(child=>child.className==='lore-entry-actions');
const editButton=entry=>actions(entry).children[0];
const deleteButton=entry=>actions(entry).children[1];

(async()=>{
 const app=surface();
 await sleep(20);
 assert.equal(app.reads(),1,'The page loads the saved pack on open');
 assert.equal(app.ids['lore-entries'].children.length,1);
 assert.equal(app.ids['lore-entries'].children[0].textContent,'No entries saved yet.');

 app.ids['lore-title'].value='Red gate';
 app.ids['lore-text'].value='A gate of red stone.';
 await app.page.save({preventDefault(){}});
 assert.deepEqual(app.getPosted(),{title:'Red gate',text:'A gate of red stone.'},'Text posts without image data');
 assert.equal(app.ids['lore-save'].disabled,false);
 assert.match(app.ids['lore-status'].textContent,/Saved “Red gate” on the host/);
 assert.equal(app.ids['lore-status'].dataset.failed,'false');
 assert.equal(app.ids['lore-entries'].children.length,1);
 assert.equal(app.ids['lore-entries'].children[0].children[0].textContent,'Red gate');
 assert.equal(editButton(app.ids['lore-entries'].children[0]).textContent,'EDIT');
 assert.equal(deleteButton(app.ids['lore-entries'].children[0]).textContent,'DELETE');
 assert.equal(editButton(app.ids['lore-entries'].children[0]).getAttribute('aria-label'),'Edit Red gate');
 assert.equal(deleteButton(app.ids['lore-entries'].children[0]).getAttribute('aria-label'),'Delete Red gate');

 // Editing fills the form and PATCHes only the edited entry.
 editButton(app.ids['lore-entries'].children[0]).listeners.click();
 assert.equal(app.ids['lore-title'].value,'Red gate');
 assert.equal(app.ids['lore-text'].value,'A gate of red stone.');
 assert.equal(app.ids['lore-save'].textContent,'SAVE CHANGES');
 assert.equal(app.ids['lore-cancel'].hidden,false);
 assert.equal(app.ids['lore-image'].disabled,true);
 assert.equal(app.ids['lore-image-label'].hidden,true);
 assert.equal(app.ids['lore-remove-image-label'].hidden,true);
 assert.equal(app.ids['lore-edit-note'].hidden,false);
 assert.match(app.ids['lore-edit-note'].textContent,/Add a new entry if you need a JPEG/);
 assert.match(app.ids['lore-status'].textContent,/Editing “Red gate”/);
 app.ids['lore-title'].value='Red arch';
 app.ids['lore-text'].value='A changed gate.\nTwo lines.';
 await app.page.save({preventDefault(){}});
 assert.equal(app.getPatched().url,'/lore-pack/'+app.entries()[0].id);
 assert.deepEqual(app.getPatched().payload,{title:'Red arch',text:'A changed gate.\nTwo lines.'});
 assert.match(app.ids['lore-status'].textContent,/Updated “Red arch” on the host/);
 assert.equal(app.entries()[0].title,'Red arch');
 assert.equal(app.entries()[0].text,'A changed gate.\nTwo lines.');
 assert.equal(app.ids['lore-save'].textContent,'SAVE ENTRY');
 assert.equal(app.ids['lore-cancel'].hidden,true);
 assert.equal(app.ids['lore-image'].disabled,false);

 // Cancel leaves the saved entry alone.
 editButton(app.ids['lore-entries'].children[0]).listeners.click();
 app.ids['lore-title'].value='Unsaved title';
 app.ids['lore-cancel'].listeners.click();
 assert.equal(app.entries()[0].title,'Red arch');
 assert.equal(app.ids['lore-title'].value,'');
 assert.match(app.ids['lore-status'].textContent,/Edit cancelled/);

 app.ids['lore-title'].value='Gate photograph';
 app.ids['lore-text'].value='';
 app.ids['lore-image'].files=[file(JPEG)];
 await app.page.save({preventDefault(){}});
 assert.equal(app.getPosted().title,'Gate photograph');
 assert.equal(Buffer.from(app.getPosted().data,'base64').compare(JPEG),0,'The exact JPEG bytes are posted as base64');
 assert.equal(app.ids['lore-entries'].children.length,2);
 const shown=app.ids['lore-entries'].children[1];
 const image=shown.children.find(child=>child.id==='img');
 assert.ok(image,'The saved entry shows its JPEG');
 assert.equal(image.src,'/lore-pack/images/img-'+app.entries()[1].id+'.jpg');
 assert.match(shown.children[shown.children.length-2].textContent,/SHA-256 aaaaaaaaaaaa/);

 // An edited JPEG entry can remove its image, but not its only content.
 editButton(shown).listeners.click();
 assert.equal(app.ids['lore-remove-image-label'].hidden,false);
 assert.equal(app.ids['lore-edit-note'].hidden,false);
 assert.match(app.ids['lore-edit-note'].textContent,/remove this JPEG and add a new entry/);
 app.ids['lore-remove-image'].checked=true;
 await assert.rejects(()=>app.page.save({preventDefault(){}}),/Enter text before you remove the JPEG/);
 assert.equal(app.ids['lore-status'].dataset.failed,'true');
 app.ids['lore-text'].value='A new caption.';
 await app.page.save({preventDefault(){}});
 assert.equal(app.getPatched().payload.remove_image,true);
 assert.equal(app.entries()[1].image,null);
 assert.equal(app.ids['lore-entries'].children.length,2);

 // Delete needs a second click, then removes the entry.
 let target=app.ids['lore-entries'].children[0],removedId=app.entries()[0].id,removeButton=deleteButton(target);
 removeButton.listeners.click();
 assert.equal(removeButton.textContent,'CONFIRM DELETE');
 assert.equal(app.getDeleted(),null);
 assert.match(app.ids['lore-status'].textContent,/Press CONFIRM DELETE/);
 assert.equal(removeButton.getAttribute('aria-label'),'Confirm delete Red arch');
 await removeButton.listeners.click();
 assert.equal(app.getDeleted(),'/lore-pack/'+removedId);
 assert.equal(app.ids['lore-entries'].children.length,1);
 assert.match(app.ids['lore-status'].textContent,/Deleted “Red arch” from the host/);

 // A host refusal leaves the entry and shows the same-computer rule.
 app.setRefuse('Lore entries can only be saved from the host computer. Open Rose on the host and try again.');
 editButton(app.ids['lore-entries'].children[0]).listeners.click();
 app.ids['lore-title'].value='Network edit';
 await assert.rejects(()=>app.page.save({preventDefault(){}}),/host computer/);
 assert.equal(app.ids['lore-status'].textContent,'Lore entries can only be saved from the host computer. Open Rose on the host and try again.');
 assert.equal(app.ids['lore-status'].dataset.failed,'true');
 app.page.cancel();
 target=app.ids['lore-entries'].children[0];removeButton=deleteButton(target);
 removeButton.listeners.click();
 await assert.rejects(()=>removeButton.listeners.click(),/host computer/);
 assert.equal(app.entries().length,1);
 assert.equal(removeButton.textContent,'DELETE');
 app.setRefuse(null);

 app.ids['lore-title'].value='Network entry';
 app.ids['lore-text'].value='This must not be saved.';
 app.setRefuse('Lore entries can only be saved from the host computer. Open Rose on the host and try again.');
 await assert.rejects(()=>app.page.save({preventDefault(){}}),/host computer/);
 assert.equal(app.ids['lore-status'].textContent,'Lore entries can only be saved from the host computer. Open Rose on the host and try again.');
 assert.equal(app.ids['lore-status'].dataset.failed,'true');
 app.setRefuse(null);

 app.ids['lore-title'].value='Big photograph';
 app.ids['lore-text'].value='';
 app.ids['lore-image'].files=[{name:'large.jpg',size:4*1024*1024+1,arrayBuffer:async()=>{throw Error('The oversized file must not be read');}}];
 await assert.rejects(()=>app.page.save({preventDefault(){}}),/4 MiB/);
 assert.equal(app.ids['lore-status'].dataset.failed,'true');
 assert.match(app.ids['lore-status'].textContent,/4 MiB/);

 console.log('PASS: lore-pack page — saves, edits, removes a JPEG and deletes entries; refuses an oversized file before reading and shows the host-computer refusal.');
})().catch(error=>{console.error(error);process.exitCode=1;});
