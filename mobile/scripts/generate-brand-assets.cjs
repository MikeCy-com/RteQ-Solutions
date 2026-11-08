/* Generate the official RTEQ orange-mark icon assets without external dependencies.
 * Source geometry is traced from the approved RteQ Icon artwork (transparent).
 * Run from this package: node scripts/generate-brand-assets.cjs
 */
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const points = [[51,13],[173,110],[603,110],[604,112],[563,192],[135,192],[13,460],[13,463],[196,463],[272,295],[274,293],[300,293],[635,534],[886,534],[538,288],[554,286],[615,284],[657,278],[693,267],[713,256],[727,244],[742,224],[760,191],[804,85],[809,63],[809,48],[805,35],[794,23],[778,16],[761,13]];
const orange=[255,165,27], dark=[12,17,24];
const crcTable=Array.from({length:256},(_,i)=>{let c=i;for(let j=0;j<8;j++)c=(c&1)?(0xedb88320^(c>>>1)):(c>>>1);return c>>>0;});
function chunk(tag, data){const tagBuf=Buffer.from(tag);const len=Buffer.alloc(4);len.writeUInt32BE(data.length);let c=0xffffffff;for(const b of Buffer.concat([tagBuf,data]))c=crcTable[(c^b)&255]^(c>>>8);const crc=Buffer.alloc(4);crc.writeUInt32BE((c^0xffffffff)>>>0);return Buffer.concat([len,tagBuf,data,crc]);}
function png(size, mode){
 const rows=Buffer.alloc(size*(1+size*4));const s=size*0.77/873;const offX=(size-873*s)/2;const offY=(size-521*s)/2;
 const poly=points.map(([x,y])=>[(x-13)*s+offX,(y-13)*s+offY]);
 for(let y=0;y<size;y++){
  const spans=[];
  for(const sy of [y+0.25,y+0.75]){
   const intersections=[];
   for(let i=0,j=poly.length-1;i<poly.length;j=i++){
    const a=poly[j],b=poly[i];if((a[1]<=sy&&b[1]>sy)||(b[1]<=sy&&a[1]>sy))intersections.push(a[0]+(sy-a[1])*(b[0]-a[0])/(b[1]-a[1]));
   }
   intersections.sort((a,b)=>a-b);spans.push(intersections);
  }
  for(let x=0;x<size;x++){
   let cover=0;
   for(const intersections of spans)for(let i=0;i+1<intersections.length;i+=2){cover+=Math.max(0,Math.min(1,intersections[i+1]-x)-Math.max(0,intersections[i]-x));}
   cover=Math.max(0,Math.min(1,cover/2));const k=y*(size*4+1)+1+x*4;
   if(mode==='transparent'){
    rows[k]=orange[0];rows[k+1]=orange[1];rows[k+2]=orange[2];rows[k+3]=Math.round(255*cover);
   }else if(mode==='monochrome'){
    rows[k]=255;rows[k+1]=255;rows[k+2]=255;rows[k+3]=Math.round(255*cover);
   }else if(mode==='background'){
    for(let c=0;c<3;c++)rows[k+c]=dark[c];rows[k+3]=255;
   }else{
    for(let c=0;c<3;c++)rows[k+c]=Math.round(dark[c]*(1-cover)+orange[c]*cover);rows[k+3]=255;
   }
  }
 }
 const head=Buffer.alloc(13);head.writeUInt32BE(size,0);head.writeUInt32BE(size,4);head[8]=8;head[9]=6;
 return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',head),chunk('IDAT',zlib.deflateSync(rows,{level:9})),chunk('IEND',Buffer.alloc(0))]);
}
function main(){const out=path.resolve(__dirname,'../assets');fs.mkdirSync(out,{recursive:true});const set=[['icon.png',1024,'opaque'],['android-icon-foreground.png',1024,'transparent'],['android-icon-background.png',64,'background'],['android-icon-monochrome.png',1024,'monochrome'],['splash-icon.png',1024,'transparent'],['favicon.png',96,'transparent']];for(const[name,size,mode]of set)fs.writeFileSync(path.join(out,name),png(size,mode));console.log('RTEQ native app brand assets generated from official icon.');}
if(require.main===module)main();
module.exports={png};
