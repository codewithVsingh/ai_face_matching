import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
if (!process.env.QA_PLAYWRIGHT_MODULE) throw new Error('Set QA_PLAYWRIGHT_MODULE to an existing Playwright index.mjs; no website runtime dependency is needed.');
const { chromium } = await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
const output = path.resolve('../docs/website-research/evidence/implementation');
await fs.mkdir(output, {recursive:true});
const browser = await chromium.launch({executablePath:process.env.QA_CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
try {
 const context = await browser.newContext({viewport:{width:1440,height:960}});
 const page = await context.newPage();
 const client = await context.newCDPSession(page);
 await client.send('Performance.enable');
 await client.send('Tracing.start',{categories:'devtools.timeline,v8,blink.user_timing,disabled-by-default-devtools.timeline',transferMode:'ReturnAsStream'});
 const runs=[];
 for(let i=0;i<3;i++) {
  await page.goto('http://127.0.0.1:4322/',{waitUntil:'networkidle'});
  await page.evaluate(()=>document.fonts.ready);
  const metrics=await client.send('Performance.getMetrics');
  runs.push({run:i+1,metrics:Object.fromEntries(metrics.metrics.map(m=>[m.name,m.value])),navigation:await page.evaluate(()=>performance.getEntriesByType('navigation')[0].toJSON()),resources:await page.evaluate(()=>performance.getEntriesByType('resource').map(r=>({name:r.name,duration:r.duration}))),scripts:await page.locator('script').count()});
 }
 await page.screenshot({path:path.join(output,'before-home-1440.png'),fullPage:true});
 const traceDone=new Promise(resolve=>client.once('Tracing.tracingComplete',resolve));
 await client.send('Tracing.end');
 const {stream}=await traceDone;
 let raw='';
 while(true){const chunk=await client.send('IO.read',{handle:stream});raw+=chunk.data;if(chunk.eof)break;}
 await client.send('IO.close',{handle:stream});
 await fs.writeFile(path.join(output,'before-home-trace.json'),raw);
 const trace=JSON.parse(raw);
 const tasks=trace.traceEvents.filter(e=>e.ph==='X'&&e.dur>50000).map(e=>({name:e.name,category:e.cat,durationMs:e.dur/1000,pid:e.pid,tid:e.tid})).sort((a,b)=>b.durationMs-a.durationMs);
 await fs.writeFile(path.join(output,'before-home-browser-metrics.json'),JSON.stringify({date:new Date().toISOString(),browser:browser.version(),runs,longEvents:tasks.slice(0,40)},null,2));
 console.log(JSON.stringify({browser:browser.version(),runs:runs.map(r=>({run:r.run,scripts:r.scripts,domLoadedMs:r.navigation.domContentLoadedEventEnd,taskSeconds:r.metrics.TaskDuration,scriptSeconds:r.metrics.ScriptDuration,layoutSeconds:r.metrics.LayoutDuration,styleSeconds:r.metrics.RecalcStyleDuration})),longEvents:tasks.slice(0,12)},null,2));
} finally {await browser.close();}
