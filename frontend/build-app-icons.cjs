// Make opaque launcher icons from the exact straight-line RteQ mark in this repo.
// No remote image requests, native tools or extra runtime dependencies.
const fs=require('node:fs');
const path=require('node:path');
const {deflateSync}=require('node:zlib');
const source=fs.readFileSync(path.join(__dirname,'public/brand/rteq-icon.svg'),'utf8');
const mark=source.match(/transform="translate\(0 (\d+)\)" fill="#ffa51b" d="M([\d, ]+)Z"/);
if(!mark)throw Error('Review the launcher icon after changing the RteQ vector');
const points=mark[2].trim().split(/\s+/).map(pair=>pair.split(',').map(Number));
const uint=n=>{const b=Buffer.alloc(4);b.writeUInt32BE(n>>>0);return b;};
function chunk(type,data){
 const bytes=Buffer.concat([Buffer.from(type),data]);
 let crc=0xffffffff;
 for(const byte of bytes){
  crc^=byte;
  for(let n=0;n<8;n++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);
 }
 return Buffer.concat([uint(data.length),bytes,uint(~crc)]);
}
function icon(size,scale){
 const side=size*4;
 const edges=points.map(([x,y])=>[.5*side+(x-450)*side*scale/900,.5*side+(y+Number(mark[1])-450)*side*scale/900]);
 const coverage=new Uint8Array(size*size);
 for(let y=.5;y<side;y++){
  const hits=[];
  for(let i=0;i<edges.length;i++){
   const [x0,y0]=edges[i], [x1,y1]=edges[(i+1)%edges.length];
   if((y0>y)!==(y1>y))hits.push(x0+(y-y0)*(x1-x0)/(y1-y0));
  }
  hits.sort((a,b)=>a-b);
  for(let i=0;i<hits.length;i+=2)
   for(let x=Math.ceil(hits[i]-.5);x+.5<hits[i+1];x++)coverage[(y>>2)*size+(x>>2)]++;
 }
 const raw=Buffer.alloc((3*size+1)*size);
 const bg=[16,17,20],fg=[255,165,27];
 for(let i=0;i<coverage.length;i++)
  for(let c=0;c<3;c++)raw[3*i+Math.floor(i/size)+1+c]=Math.round(bg[c]+(fg[c]-bg[c])*coverage[i]/16);
 return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),
  chunk('IHDR',Buffer.concat([uint(size),uint(size),Buffer.from([8,2,0,0,0])])),
  chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
}
for(const [name,size,scale] of [['180',180,.74],['192',192,.79],['512',512,.79],['maskable',512,.66]])
 fs.writeFileSync(path.join(__dirname,'build/brand/rteq-'+name+'.png'),icon(size,scale));
