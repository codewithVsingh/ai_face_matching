import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);const sharp=require(require.resolve('sharp',{paths:[path.dirname(require.resolve('astro'))]}));
const out=path.resolve('../docs/website-research/evidence/implementation');const images=[];
for(const dir of ['assets/source','public/images'])for(const file of await fs.readdir(dir)){
 const src=path.join(dir,file);const data=await fs.readFile(src);const m=await sharp(data).metadata();
 images.push({file:src.replaceAll('\\','/'),bytes:data.length,sha256:createHash('sha256').update(data).digest('hex'),format:m.format,width:m.width,height:m.height,exif:Boolean(m.exif),xmp:Boolean(m.xmp),iptc:Boolean(m.iptc),icc:Boolean(m.icc)});
}
await fs.writeFile(path.join(out,'asset-audit.json'),JSON.stringify({date:new Date().toISOString(),images,publicMetadataStripped:images.filter(i=>i.file.startsWith('public')).every(i=>!i.exif&&!i.xmp&&!i.iptc&&!i.icc)},null,2));
const pages=['home','how-it-works','features','for-photographers','for-event-organisers','privacy','faq','contact','404'];
for(const width of [390,768,1440]){
 const cellWidth=width===390?240:340;const pad=24;const cellHeight=[];const thumbs=[];
 for(const page of pages){const input=path.join(out,'final',`${page}-${width}.png`);const meta=await sharp(input).metadata();const height=Math.round(meta.height*cellWidth/meta.width);thumbs.push(await sharp(input).resize(cellWidth).png().toBuffer());cellHeight.push(height+34);}
 const rowHeights=[0,1,2].map(row=>Math.max(...cellHeight.slice(row*3,row*3+3))+pad);const totalHeight=rowHeights.reduce((a,b)=>a+b,0)+pad;
 const composites=[];let y=pad;
 for(let row=0;row<3;row++){for(let col=0;col<3;col++){const i=row*3+col;const x=pad+col*(cellWidth+pad);const label=Buffer.from(`<svg width="${cellWidth}" height="30"><text x="0" y="20" font-family="Arial" font-size="15" fill="#1c1917">${pages[i]} · ${width}px</text></svg>`);composites.push({input:label,left:x,top:y},{input:thumbs[i],left:x,top:y+34});}y+=rowHeights[row];}
 await sharp({create:{width:3*cellWidth+4*pad,height:totalHeight,channels:3,background:'#e7e2da'}}).composite(composites).jpeg({quality:86}).toFile(path.join(out,`review-board-${width}.jpg`));
}
console.log(JSON.stringify({assets:images.length,publicMetadataStripped:images.filter(i=>i.file.startsWith('public')).every(i=>!i.exif&&!i.xmp&&!i.iptc&&!i.icc),boards:3}));
