import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(path.resolve('../website/package.json'));
const sharp=require(require.resolve('sharp',{paths:[path.dirname(require.resolve('astro'))]}));
const out=path.resolve('../docs/portal-ui-refresh/evidence');
const names=['login','register','app','app-events-sample-event','app-events-sample-event-albums','app-events-sample-event-people','app-events-sample-event-sharing','app-events-sample-event-settings','app-activity','app-account','app-account-security','app-storage'];
const labels=['Login','Registration','Events','Photos','Albums','People','Sharing','Event settings','Activity','Profile','Security','Storage'];
for(const viewport of [390,1440]){
 const width=viewport===390?220:340,pad=24;const buffers=[],heights=[];
 for(const name of names){const file=path.join(out,`${name}-${viewport}.png`);const m=await sharp(file).metadata();buffers.push(await sharp(file).resize(width).toBuffer());heights.push(Math.round(m.height*width/m.width)+35);}
 const rowHeights=[0,1,2,3].map(r=>Math.max(...heights.slice(r*3,r*3+3))+pad);let top=pad;const layers=[];
 for(let row=0;row<4;row++){for(let col=0;col<3;col++){const i=row*3+col,left=pad+col*(width+pad);layers.push({input:Buffer.from(`<svg width="${width}" height="30"><text x="0" y="20" font-family="Arial" font-size="14" fill="#253351">${labels[i]} · ${viewport}px</text></svg>`),left,top},{input:buffers[i],left,top:top+35});}top+=rowHeights[row];}
 await sharp({create:{width:3*width+4*pad,height:top,channels:3,background:'#e3e8f2'}}).composite(layers).jpeg({quality:86}).toFile(path.join(out,`review-board-${viewport}.jpg`));
}
console.log('Created desktop/mobile review boards from actual screenshots');
