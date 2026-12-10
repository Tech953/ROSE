'use strict';
/* The lore-pack page saves text, a measured JPEG, and shows host refusals. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..'),read=name=>fs.readFileSync(path.join(root,'static',name),'utf8');
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const JPEG=Buffer.from([0xff,0xd8,0xff,0xe0,0,16,0x4a,0x46,0x49,0x46,0,1,0xff,0xd9]);

function surface(){
 let pack={format:'Rose-lore-pack',version:1,entries:[]},posted=null,refuse=null,reads=0;
 const ids={};
 const node=id=>({id,textContent:'',value:'',disabled:false,dataset:{},children:[],files:[],listeners:{},
  addEventListener(type,fn){this.listeners[type]=fn;},
  appendChild(child){this.children.push(child);return child;},
  replaceChildren(){this.children=[];this.textContent='';},
  reset(){ids['lore-title'].value='';ids['lore-text'].value='';ids['lore-image'].files=[];}});
 for(const id of ['lore-form','lore-title','lore-text','lore-image','lore-save','lore-status','lore-entries'])ids[id]=node(id);
 const document={getElementById:id=>ids[id]||null,createElement:name=>node(name)};
 const fetch=async(url,options)=>{
  if(url==='/lore-pack.json'){reads++;return {ok:true,json:async()=>({...pack,entries:pack.entries.map(entry=>({...entry}))})};}
  if(url==='/lore-pack'){
   posted=JSON.parse(options.body);
   if(refuse)return {ok:false,status:403,json:async()=>({error:refuse})};
   const entry={id:'abcd1234',title:posted.title,text:posted.text||'',image:posted.data?{file:'img-abcd1234.jpg',bytes:JPEG.length,sha256:'a'.repeat(64)}:null};
   pack.entries.push(entry);
   return {ok:true,status:201,json:async()=>({entry})};
  }
  throw Error('Unexpected URL '+url);
 };
 const context={console,document,fetch,TextEncoder,btoa:value=>Buffer.from(value,'latin1').toString('base64')};
 context.window=context;
 vm.createContext(context);
 vm.runInContext(read('lore-pack.js'),context,{filename:'lore-pack.js'});
 return {ids,context,page:context.window.RoseLorePack,getPosted:()=>posted,setRefuse:value=>{refuse=value;},reads:()=>reads};
}
const file=(bytes,{name='gate.jpg'}={})=>({name,size:bytes.length,arrayBuffer:async()=>Uint8Array.from(bytes).buffer});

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
 assert.equal(image.src,'/lore-pack/images/img-abcd1234.jpg');
 assert.match(shown.children[shown.children.length-1].textContent,/SHA-256 aaaaaaaaaaaa/);

 app.ids['lore-title'].value='Big photograph';
 app.ids['lore-image'].files=[{name:'large.jpg',size:4*1024*1024+1,arrayBuffer:async()=>{throw Error('The oversized file must not be read');}}];
 await assert.rejects(()=>app.page.save({preventDefault(){}}),/4 MiB/);
 assert.equal(app.ids['lore-status'].dataset.failed,'true');
 assert.match(app.ids['lore-status'].textContent,/4 MiB/);

 app.setRefuse('Lore entries can only be saved from the host computer. Open Rose on the host and try again.');
 app.ids['lore-image'].files=[];
 app.ids['lore-title'].value='Network entry';
 app.ids['lore-text'].value='This must not be saved.';
 await assert.rejects(()=>app.page.save({preventDefault(){}}),/host computer/);
 assert.equal(app.ids['lore-status'].textContent,'Lore entries can only be saved from the host computer. Open Rose on the host and try again.');
 assert.equal(app.ids['lore-status'].dataset.failed,'true');

 console.log('PASS: lore-pack page — loads entries, saves text and exact JPEG bytes, refuses an oversized file before reading, and shows the host-computer refusal.');
})().catch(error=>{console.error(error);process.exitCode=1;});
