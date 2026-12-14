// Read-only render ablations of the unmodified HEAD website. No product source is changed.
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const out=path.resolve('../docs/website-research/evidence/implementation');const original=await fs.readFile('.qa-baseline/dist/index.html','utf8');
const variants={original,sansOnly:original.replace('</head>','<style>*{font-family:Arial,sans-serif!important}</style></head>'),noEmoji:original.replace(/[\p{Extended_Pictographic}\uFE0F]/gu,''),sansNoEmoji:original.replace(/[\p{Extended_Pictographic}\uFE0F]/gu,'').replace('</head>','<style>*{font-family:Arial,sans-serif!important}</style></head>')};
const rows=[];
// Interleave variants across three rounds rather than warming only the last variant.
for(let run=1;run<=3;run++)for(const [variant,html] of Object.entries(variants)){
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{const context=await browser.newContext({viewport:{width:412,height:823},deviceScaleFactor:1.75,isMobile:true});const page=await context.newPage();
 await page.route('http://127.0.0.1:4324/',r=>r.fulfill({contentType:'text/html',body:html}));
 const cdp=await context.newCDPSession(page);await cdp.send('Performance.enable');await cdp.send('Emulation.setCPUThrottlingRate',{rate:4});
 await page.goto('http://127.0.0.1:4324/',{waitUntil:'networkidle'});const m=Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(x=>[x.name,x.value]));
 rows.push({variant,run,layoutMs:m.LayoutDuration*1000,styleMs:m.RecalcStyleDuration*1000,scriptMs:m.ScriptDuration*1000,taskMs:m.TaskDuration*1000,layouts:m.LayoutCount,fonts:await page.evaluate(()=>({body:getComputedStyle(document.body).fontFamily,heading:getComputedStyle(document.querySelector('h1')).fontFamily})),scripts:await page.locator('script').count()});console.log(JSON.stringify(rows.at(-1)));
 }finally{await browser.close();}
}
const median=a=>a.sort((a,b)=>a-b)[1];const medians=Object.keys(variants).map(variant=>({variant,...Object.fromEntries(['layoutMs','styleMs','scriptMs','taskMs'].map(k=>[k,median(rows.filter(r=>r.variant===variant).map(r=>r[k]))]))}));
await fs.writeFile(path.join(out,'baseline-ablation.json'),JSON.stringify({date:new Date().toISOString(),method:'HEAD source rebuilt unchanged; twelve sequential fresh Chrome instances; 4x actual CDP CPU slowdown, 412x823, interleaved font/emoji ablations; not Lighthouse simulation scores',rows,medians},null,2));console.log(JSON.stringify(medians,null,2));
