// Sequential Lighthouse measurements. All completed reports are retained; summaries use medians.
import fs from 'node:fs/promises';
import path from 'node:path';
import {spawn} from 'node:child_process';
const cli=process.env.QA_LIGHTHOUSE_CLI;if(!cli)throw new Error('Set QA_LIGHTHOUSE_CLI to existing Lighthouse CLI; no package installation required.');
const out=path.resolve('../docs/website-research/evidence/implementation/performance');await fs.mkdir(out,{recursive:true});
const append=process.argv.includes('--append-features');
const all=append?JSON.parse(await fs.readFile(path.join(out,'runs.json'))):[];const median=a=>[...a].sort((a,b)=>a-b)[Math.floor(a.length/2)];
if(append&&(all.length!==18||all.some(r=>r.page==='features')))throw new Error('Append requires the completed original 18-run matrix.');
for(const page of append?['features']:['home','how','privacy','features'])for(const profile of ['desktop','mobile'])for(let run=1;run<=3;run++){
 const route={home:'/',how:'/how-it-works/',privacy:'/privacy/',features:'/features/'}[page];const file=path.join(out,`${page}-${profile}-${run}.report.json`);
 const args=[cli,'http://127.0.0.1:4323'+route,'--output=json','--output-path='+file,'--only-categories=performance,accessibility,best-practices,seo','--quiet','--no-enable-error-reporting','--chrome-flags=--headless --disable-extensions --no-first-run --no-default-browser-check'];
 if(profile==='desktop')args.push('--preset=desktop');if(page==='home'&&run===1)args.push('--save-assets');
 console.log(`START ${page} ${profile} ${run}/3`);const start=Date.now();
 let stderr='';const exit=await new Promise((resolve,reject)=>{const child=spawn(process.execPath,args,{windowsHide:true,env:{...process.env,CHROME_PATH:'C:/Program Files/Google/Chrome/Application/chrome.exe'}});child.stderr.on('data',d=>stderr+=d);child.on('error',reject);child.on('close',resolve);});
 await fs.writeFile(file.replace('.report.json','.log.txt'),`exit=${exit}\nelapsedMs=${Date.now()-start}\n${stderr}`);
 try{const j=JSON.parse(await fs.readFile(file));const a=j.audits;const row={page,profile,run,file:path.basename(file),exit,fetchTime:j.fetchTime,warnings:j.runWarnings,scores:Object.fromEntries(Object.entries(j.categories).map(([k,v])=>[k,Math.round(v.score*100)])),lcp:a['largest-contentful-paint'].numericValue,cls:a['cumulative-layout-shift'].numericValue,tbt:a['total-blocking-time'].numericValue,fcp:a['first-contentful-paint'].numericValue,ttfb:a['server-response-time']?.numericValue,bytes:a['total-byte-weight']?.numericValue,mainThread:a['mainthread-work-breakdown']?.numericValue};all.push(row);console.log(JSON.stringify(row));}catch(error){all.push({page,profile,run,file,exit,error:String(error)});console.log('FAILED '+String(error));}
 await fs.writeFile(path.join(out,'runs.json'),JSON.stringify(all,null,2));
}
const groups=[];for(const page of ['home','how','privacy','features'])for(const profile of ['desktop','mobile']){const rows=all.filter(r=>r.page===page&&r.profile===profile&&!r.error);groups.push({page,profile,count:rows.length,scores:Object.fromEntries(['performance','accessibility','best-practices','seo'].map(k=>[k,median(rows.map(r=>r.scores[k]))])),lcp:median(rows.map(r=>r.lcp)),cls:median(rows.map(r=>r.cls)),tbt:median(rows.map(r=>r.tbt)),fcp:median(rows.map(r=>r.fcp)),mainThread:median(rows.map(r=>r.mainThread)),scoreRange:[Math.min(...rows.map(r=>r.scores.performance)),Math.max(...rows.map(r=>r.scores.performance))]});}
await fs.writeFile(path.join(out,'medians.json'),JSON.stringify({date:new Date().toISOString(),method:'24 sequential fresh-browser simulated-throttling Lighthouse runs; local indexable build; medians of 3; no concurrent site QA/build/test work',groups},null,2));console.log(JSON.stringify(groups,null,2));
