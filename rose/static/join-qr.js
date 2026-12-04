'use strict';
/* Join links for a shared host: /j/<room code>, and a dependency-free QR for them. */
window.RoseJoinQr={};
(()=>{
 const P=window.RoseJoinQr;
 // Room codes come from the host's own alphabet: no I, O, 0 or 1.
 const ALPHABET='ABCDEFGHJKLMNPQRSTUVWXYZ23456789',CODE=8;
 const LOOPBACK=['localhost','127.0.0.1','0.0.0.0','::1','[::1]'];
 // Error correction M, versions 1-7. Every block in these versions is the same size.
 const VERSIONS=[null,
  {total:26,data:16,ec:10,blocks:1,align:[]},
  {total:44,data:28,ec:16,blocks:1,align:[6,18]},
  {total:70,data:44,ec:26,blocks:1,align:[6,22]},
  {total:100,data:64,ec:18,blocks:2,align:[6,26]},
  {total:134,data:86,ec:24,blocks:2,align:[6,30]},
  {total:172,data:108,ec:16,blocks:4,align:[6,34]},
  {total:196,data:124,ec:18,blocks:4,align:[6,22,38]}
 ];
 const MASKS=[
  (row,col)=>(row+col)%2===0,
  row=>row%2===0,
  (row,col)=>col%3===0,
  (row,col)=>(row+col)%3===0,
  (row,col)=>(Math.floor(row/2)+Math.floor(col/3))%2===0,
  (row,col)=>(row*col)%2+(row*col)%3===0,
  (row,col)=>((row*col)%2+(row*col)%3)%2===0,
  (row,col)=>((row*col)%3+(row+col)%2)%2===0
 ];

 function codeFromPath(pathname){
  const match=/^\/j\/([A-Za-z0-9]{8})\/?$/.exec(String(pathname||''));
  if(!match)return '';
  const code=match[1].toUpperCase();
  return [...code].every(c=>ALPHABET.includes(c))?code:'';
 }
 function url(origin,code){
  const clean=String(origin||'').replace(/\/+$/,'');
  return clean&&code?clean+'/j/'+code:'';
 }
 function isLocalHost(hostname){return LOOPBACK.includes(String(hostname||'').toLowerCase());}

 function utf8(text){
  const out=[];
  for(const char of String(text)){
   const point=char.codePointAt(0);
   if(point<0x80)out.push(point);
   else if(point<0x800)out.push(0xc0|point>>6,0x80|point&63);
   else if(point<0x10000)out.push(0xe0|point>>12,0x80|point>>6&63,0x80|point&63);
   else out.push(0xf0|point>>18,0x80|point>>12&63,0x80|point>>6&63,0x80|point&63);
  }
  return out;
 }

 const gf={exp:[],log:[]};
 for(let i=0,x=1;i<255;i++){gf.exp[i]=x;gf.log[x]=i;x<<=1;if(x&0x100)x^=0x11d;}
 for(let i=255;i<512;i++)gf.exp[i]=gf.exp[i-255];
 const multiply=(a,b)=>a&&b?gf.exp[gf.log[a]+gf.log[b]]:0;
 function generator(degree){
  let poly=[1];
  for(let i=0;i<degree;i++){
   const next=new Array(poly.length+1).fill(0);
   for(let j=0;j<poly.length;j++){next[j]^=poly[j];next[j+1]^=multiply(poly[j],gf.exp[i]);}
   poly=next;
  }
  return poly;
 }
 function remainder(data,degree){
  const gen=generator(degree),out=new Array(degree).fill(0);
  for(const value of data){
   const factor=value^out[0];
   out.shift();out.push(0);
   for(let i=0;i<degree;i++)out[i]^=multiply(gen[i+1],factor);
  }
  return out;
 }

 function payload(text){
  const bytes=utf8(text);
  const version=VERSIONS.findIndex((table,index)=>index>0&&12+bytes.length*8<=table.data*8);
  if(version<1)throw Error('This host address needs a larger QR than the launcher draws.');
  return {bytes,version};
 }
 function codewords(bytes,table,version){
  const bits=[];
  const push=(value,length)=>{for(let i=length-1;i>=0;i--)bits.push(value>>i&1);};
  push(0b0100,4);push(bytes.length,version<10?8:16);
  for(const byte of bytes)push(byte,8);
  const capacity=table.data*8;
  for(let i=0;i<4&&bits.length<capacity;i++)bits.push(0);
  while(bits.length%8)bits.push(0);
  const words=[];
  for(let i=0;i<bits.length;i+=8)words.push(parseInt(bits.slice(i,i+8).join(''),2));
  for(let pad=0;words.length<table.data;pad++)words.push(pad%2?0x11:0xec);
  const size=table.data/table.blocks,blocks=[];
  for(let i=0;i<table.blocks;i++){
   const data=words.slice(i*size,(i+1)*size);
   blocks.push({data,ec:remainder(data,table.ec)});
  }
  const out=[];
  for(let i=0;i<size;i++)for(const block of blocks)out.push(block.data[i]);
  for(let i=0;i<table.ec;i++)for(const block of blocks)out.push(block.ec[i]);
  return out;
 }

 function formatBits(mask){
  const data=0<<3|mask; // error correction M is 00
  let value=data<<10;
  for(let i=14;i>=10;i--)if(value>>i&1)value^=0x537<<(i-10);
  return (data<<10|value)^0x5412;
 }
 function versionBits(version){
  let value=version<<12;
  for(let i=17;i>=12;i--)if(value>>i&1)value^=0x1f25<<(i-12);
  return version<<12|value;
 }

 function matrix(version,words,mask){
  const table=VERSIONS[version],size=version*4+17;
  const modules=[],reserved=[];
  for(let row=0;row<size;row++){modules.push(new Array(size).fill(false));reserved.push(new Array(size).fill(false));}
  const put=(row,col,dark)=>{modules[row][col]=dark;reserved[row][col]=true;};
  for(const [baseRow,baseCol] of [[0,0],[size-7,0],[0,size-7]]){
   for(let r=-1;r<=7;r++)for(let c=-1;c<=7;c++){
    const row=baseRow+r,col=baseCol+c;
    if(row<0||row>=size||col<0||col>=size)continue;
    put(row,col,r>=0&&r<=6&&c>=0&&c<=6&&(r===0||r===6||c===0||c===6||r>=2&&r<=4&&c>=2&&c<=4));
   }
  }
  for(const row of table.align)for(const col of table.align){
   if(reserved[row][col])continue;
   for(let r=-2;r<=2;r++)for(let c=-2;c<=2;c++)put(row+r,col+c,Math.max(Math.abs(r),Math.abs(c))!==1);
  }
  for(let i=8;i<size-8;i++){
   if(!reserved[6][i])put(6,i,i%2===0);
   if(!reserved[i][6])put(i,6,i%2===0);
  }
  const drawFormat=bits=>{
   for(let i=0;i<15;i++){
    const dark=(bits>>i&1)===1;
    if(i<6)put(i,8,dark);
    else if(i<8)put(i+1,8,dark);
    else put(size-15+i,8,dark);
   }
   for(let i=0;i<15;i++){
    const dark=(bits>>i&1)===1;
    if(i<8)put(8,size-i-1,dark);
    else if(i<9)put(8,7,dark);
    else put(8,15-i-1,dark);
   }
   put(size-8,8,true);
  };
  drawFormat(0);
  if(version>=7){
   const bits=versionBits(version);
   for(let i=0;i<18;i++){
    const dark=(bits>>i&1)===1;
    put(Math.floor(i/3),size-11+i%3,dark);
    put(size-11+i%3,Math.floor(i/3),dark);
   }
  }
  const test=MASKS[mask];
  let row=size-1,step=-1,bit=7,index=0;
  for(let col=size-1;col>0;col-=2){
   if(col===6)col--;
   for(;;){
    for(let c=0;c<2;c++){
     const x=col-c;
     if(reserved[row][x])continue;
     let dark=index<words.length&&(words[index]>>bit&1)===1;
     if(test(row,x))dark=!dark;
     modules[row][x]=dark;
     if(--bit<0){bit=7;index++;}
    }
    row+=step;
    if(row<0||row>=size){row-=step;step=-step;break;}
   }
  }
  drawFormat(formatBits(mask));
  return {modules,size};
 }

 function penalty(modules){
  const size=modules.length;
  let score=0;
  const lineScore=line=>{
   let total=0,run=1;
   for(let i=1;i<=line.length;i++){
    if(i<line.length&&line[i]===line[i-1])run++;
    else{if(run>=5)total+=3+run-5;run=1;}
   }
   return total;
  };
  for(let i=0;i<size;i++){score+=lineScore(modules[i]);score+=lineScore(modules.map(row=>row[i]));}
  for(let row=0;row<size-1;row++)for(let col=0;col<size-1;col++){
   const value=modules[row][col];
   if(value===modules[row][col+1]&&value===modules[row+1][col]&&value===modules[row+1][col+1])score+=3;
  }
  const first=[true,false,true,true,true,false,true,false,false,false,false];
  const second=[false,false,false,false,true,false,true,true,true,false,true];
  const matches=(line,at,pattern)=>pattern.every((value,i)=>line[at+i]===value);
  for(let i=0;i<size;i++){
   const column=modules.map(row=>row[i]);
   for(let at=0;at<=size-11;at++){
    if(matches(modules[i],at,first)||matches(modules[i],at,second))score+=40;
    if(matches(column,at,first)||matches(column,at,second))score+=40;
   }
  }
  let dark=0;
  for(const row of modules)for(const value of row)if(value)dark++;
  return score+Math.floor(Math.abs(dark*20-size*size*10)/(size*size))*10;
 }

 function encode(text,options={}){
  const {bytes,version}=payload(text),table=VERSIONS[version],words=codewords(bytes,table,version);
  if(options.mask!==undefined){
   const fixed=matrix(version,words,options.mask);
   return {version,size:fixed.size,mask:options.mask,modules:fixed.modules};
  }
  let best=null;
  for(let mask=0;mask<8;mask++){
   const candidate=matrix(version,words,mask),score=penalty(candidate.modules);
   if(!best||score<best.score)best={...candidate,score,mask};
  }
  return {version,size:best.size,mask:best.mask,modules:best.modules};
 }

 function svg(text,options={}){
  const {modules,size,version,mask,score}=encode(text),scale=options.scale||4,border=options.border??3;
  const units=size+border*2;
  let path='';
  for(let row=0;row<size;row++)for(let col=0;col<size;col++){
   if(modules[row][col])path+=`M${col+border} ${row+border}h1v1h-1z`;
  }
  return {version,mask,size,units,score,modules,markup:
   `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${units} ${units}" width="${units*scale}" height="${units*scale}" shape-rendering="crispEdges" role="img" aria-label="${options.label||'Join link'}">`+
   `<rect width="${units}" height="${units}" fill="#ffffff"/>`+
   `<path d="${path}" fill="#0b100f"/></svg>`};
 }

 P.codeFromPath=codeFromPath;P.url=url;P.isLocalHost=isLocalHost;
 P.encode=encode;P.svg=svg;P.codeLength=CODE;P.alphabet=ALPHABET;
})();
