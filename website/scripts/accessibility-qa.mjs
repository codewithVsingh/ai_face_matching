import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const {chromium}=await import(pathToFileURL(process.env.QA_PLAYWRIGHT_MODULE).href);
if(!process.env.QA_AXE_PATH)throw new Error('Set QA_AXE_PATH to an existing local axe.min.js; it is test tooling, not a site dependency.');
const out=path.resolve('../docs/website-research/evidence/implementation');
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const routes=['/','/how-it-works/','/features/','/for-photographers/','/for-event-organisers/','/privacy/','/faq/','/contact/','/404.html'];
const results=[];
try{
 const context=await browser.newContext();const page=await context.newPage();
 for(const route of routes){for(const width of [390,1440]){
  await page.setViewportSize({width,height:960});await page.goto('http://127.0.0.1:4322'+route,{waitUntil:'networkidle'});
  await page.addScriptTag({path:process.env.QA_AXE_PATH});
  const result=await page.evaluate(async()=>{const r=await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}});return {version:window.axe.version,violations:r.violations.map(v=>({id:v.id,impact:v.impact,help:v.help,nodes:v.nodes.map(n=>({target:n.target,html:n.html,failureSummary:n.failureSummary}))})),incomplete:r.incomplete.map(v=>({id:v.id,help:v.help,nodes:v.nodes.map(n=>n.target)})),passes:r.passes.length};});
  // Keep axe's incomplete checks and collect computed colours for an explicit review,
  // rather than treating an automated zero as full accessibility certification.
  result.contrastReview=await page.evaluate(incomplete=>{
   const lum=c=>{const v=c.match(/[\d.]+/g).slice(0,3).map(Number).map(n=>{n/=255;return n<=.04045?n/12.92:((n+.055)/1.055)**2.4});return .2126*v[0]+.7152*v[1]+.0722*v[2]};
   return incomplete.filter(r=>r.id==='color-contrast').flatMap(r=>r.nodes).map(target=>{const el=document.querySelector(target[0]);const style=getComputedStyle(el);let bg=el;while(bg&&getComputedStyle(bg).backgroundColor==='rgba(0, 0, 0, 0)')bg=bg.parentElement;const background=bg?getComputedStyle(bg).backgroundColor:'rgb(255, 255, 255)';const a=lum(style.color),b=lum(background);return {target,color:style.color,background,ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05),backgroundImage:bg?getComputedStyle(bg).backgroundImage:'none',fontSize:style.fontSize,fontWeight:style.fontWeight};});
  },result.incomplete);
  results.push({route,width,...result});console.log(`${route} ${width}: ${result.violations.length} violations`);
 }}
 // Open disclosures/menu are a separate state from the closed-page scans.
 await page.setViewportSize({width:390,height:844});await page.goto('http://127.0.0.1:4322/faq/',{waitUntil:'networkidle'});
 await page.locator('.mobile-nav>summary').click();await page.locator('.faq-item>summary').first().click();
 await page.addScriptTag({path:process.env.QA_AXE_PATH});
 const openState=await page.evaluate(async()=>{const r=await window.axe.run();return {violations:r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>n.target)}))};});
 await page.emulateMedia({reducedMotion:'reduce'});const reducedMotion=await page.evaluate(()=>({scroll:getComputedStyle(document.documentElement).scrollBehavior,transition:getComputedStyle(document.querySelector('.button')).transitionDuration}));
 await page.goto('http://127.0.0.1:4322/',{waitUntil:'networkidle'});
 // Native zoom changes the CSS viewport and media queries. CSS body zoom does not and is
 // retained only as an initial stress-test limitation in accessibility-initial-qa.json.
 const zoom=[];for(const scale of [2,4]){await page.setViewportSize({width:1280/scale,height:960});zoom.push({scale,cssViewport:1280/scale,overflow:await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)});}
 await page.setViewportSize({width:390,height:844});await page.emulateMedia({forcedColors:'active'});await page.keyboard.press('Tab');
 const forcedColors=await page.evaluate(()=>({active:matchMedia('(forced-colors: active)').matches,outlineWidth:getComputedStyle(document.activeElement).outlineWidth,outlineStyle:getComputedStyle(document.activeElement).outlineStyle}));
 await page.emulateMedia({forcedColors:'none'});await page.goto('http://127.0.0.1:4322/',{waitUntil:'networkidle'});
 const decorationOverlap=await page.evaluate(()=>{const d=document.querySelector('.watermark-type').getBoundingClientRect();return [...document.querySelectorAll('.bento-watermark p,.bento-watermark h3')].map(el=>{const r=el.getBoundingClientRect();return {text:el.textContent,overlap:r.left<d.right&&r.right>d.left&&r.top<d.bottom&&r.bottom>d.top};});});
 const summary={date:new Date().toISOString(),browser:browser.version(),results,openState,reducedMotion,zoom,zoomMethod:'CSS viewport reflow equivalent to 200%/400% at 1280px; native browser UI zoom and screen reader not exercised',forcedColors,decorationOverlap,totalViolations:results.reduce((n,r)=>n+r.violations.length,0)+openState.violations.length};
 await fs.writeFile(path.join(out,'accessibility-qa.json'),JSON.stringify(summary,null,2));console.log(JSON.stringify({totalViolations:summary.totalViolations,openState,reducedMotion,zoom,forcedColors},null,2));
 if(summary.totalViolations)process.exitCode=1;
}finally{await browser.close();}
